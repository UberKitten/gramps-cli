"""Typed HTTP client for the Gramps Web REST API.

Wraps the handful of endpoints gramps-cli needs, baking in the API quirks
discovered the hard way:

* Auth is JWT: ``POST /api/token/`` returns an ``access_token`` used as a
  ``Bearer`` header on every other call.
* **Item PUT/GET must NOT have a trailing slash.** ``/api/people/<handle>``
  works; ``/api/people/<handle>/`` returns 405 and silently drops the write.
  Collection endpoints (``/api/people/``) keep their trailing slash.
* The API is raw CRUD with no automatic back-references; the higher-level
  ``editor`` module is responsible for updating both sides of a relationship.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, TypeVar, cast

import httpx

from gramps_cli import tokencache
from gramps_cli.models import Addressable

if TYPE_CHECKING:
    from types import TracebackType

    from gramps_cli.config import Config

type JsonObject = dict[str, object]
type JsonList = list[JsonObject]

T = TypeVar("T", bound=Addressable)

_OK = 200
_CREATED = 201
_WRITE_OK = frozenset({_OK, _CREATED})


class ApiError(RuntimeError):
    """Raised when the API returns an unexpected status code."""

    def __init__(self, method: str, path: str, status: int, body: str) -> None:
        self.status = status
        super().__init__(f"{method} {path} -> HTTP {status}: {body[:300]}")


class GrampsClient:
    """A thin, typed client over the Gramps Web API."""

    def __init__(self, config: Config, *, timeout: float = 30.0) -> None:
        super().__init__()
        self._config = config
        self._http = httpx.Client(base_url=config.host, timeout=timeout)
        self._token: str | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP connection."""
        self._http.close()

    # -- auth -------------------------------------------------------------

    def _ensure_token(self) -> str:
        if self._token is not None:
            return self._token
        cached = tokencache.load(self._config.host, self._config.username)
        if cached is not None:
            self._token = cached
            return cached
        resp = self._http.post(
            "/api/token/",
            json={"username": self._config.username, "password": self._config.password},
        )
        if resp.status_code != _OK:
            raise ApiError("POST", "/api/token/", resp.status_code, resp.text)
        token = str(cast("JsonObject", resp.json())["access_token"])
        tokencache.store(self._config.host, self._config.username, token)
        self._token = token
        return token

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._ensure_token()}"}

    # -- low-level verbs --------------------------------------------------

    def _get_one(self, path: str) -> JsonObject:
        resp = self._http.get(path, headers=self._headers())
        if resp.status_code != _OK:
            raise ApiError("GET", path, resp.status_code, resp.text)
        return cast("JsonObject", resp.json())

    def _get_list(self, path: str, params: dict[str, str]) -> JsonList:
        resp = self._http.get(path, headers=self._headers(), params=params)
        if resp.status_code != _OK:
            raise ApiError("GET", path, resp.status_code, resp.text)
        return cast("JsonList", resp.json())

    def _put(self, path: str, body: JsonObject) -> None:
        resp = self._http.put(path, headers=self._headers(), json=body)
        if resp.status_code not in _WRITE_OK:
            raise ApiError("PUT", path, resp.status_code, resp.text)

    def _post(self, path: str, body: JsonObject) -> JsonObject | JsonList:
        resp = self._http.post(path, headers=self._headers(), json=body)
        if resp.status_code not in _WRITE_OK:
            raise ApiError("POST", path, resp.status_code, resp.text)
        return cast("JsonObject | JsonList", resp.json())

    def _delete(self, path: str) -> None:
        resp = self._http.delete(path, headers=self._headers())
        if resp.status_code not in _WRITE_OK:
            raise ApiError("DELETE", path, resp.status_code, resp.text)

    # -- generic typed CRUD ----------------------------------------------

    def list_all(self, model: type[T], pagesize: int = 500) -> list[T]:
        """Return all objects of a model type (e.g. ``client.list_all(Person)``)."""
        raw = self._get_list(f"/api/{model.api_kind}/", {"pagesize": str(pagesize)})
        return [model.model_validate(item) for item in raw]

    def get(self, model: type[T], handle: str) -> T:
        """Fetch one object by handle (no trailing slash on the item path)."""
        return model.model_validate(self._get_one(f"/api/{model.api_kind}/{handle}"))

    def update(self, obj: Addressable) -> None:
        """Write an object back (no trailing slash on the item path)."""
        self._put(f"/api/{obj.api_kind}/{obj.handle}", _dump(obj))

    def create(self, obj: Addressable) -> str:
        """Create a new object; return its handle."""
        return _handle_of(self._post(f"/api/{obj.api_kind}/", _dump(obj)))

    def delete(self, model: type[Addressable], handle: str) -> None:
        """Delete an object by handle."""
        self._delete(f"/api/{model.api_kind}/{handle}")

    # -- search / relations ----------------------------------------------

    def search(self, query: str, *, pagesize: int = 20) -> JsonList:
        """Full-text search across the tree; returns raw result objects."""
        return self._get_list("/api/search/", {"query": query, "pagesize": str(pagesize)})

    def relation(self, handle1: str, handle2: str) -> JsonObject:
        """Return the kinship relationship between two people."""
        return self._get_one(f"/api/relations/{handle1}/{handle2}")


def _dump(obj: Addressable) -> JsonObject:
    """Serialize a model for the API, using Gramps field names (``_class``)."""
    return obj.model_dump(by_alias=True)


def _handle_of(created: JsonObject | JsonList) -> str:
    """Extract a handle from a create response (object or single-item list)."""
    obj = created[0] if isinstance(created, list) else created
    return str(obj["handle"])
