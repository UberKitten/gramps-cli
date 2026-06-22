"""Tests for the typed API client (httpx mocked via respx)."""

from __future__ import annotations

import base64
import json
import time

import httpx
import pytest
import respx

from gramps_cli.client import ApiError, GrampsClient
from gramps_cli.config import Config
from gramps_cli.models import Event, Family, Note, Person, Source

HOST = "http://test.local"


def _jwt() -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": int(time.time()) + 3600}).encode()).rstrip(b"=").decode()
    return f"h.{payload}.s"


@pytest.fixture
def client(config: Config) -> GrampsClient:
    return GrampsClient(config)


def _mock_token(router: respx.Router) -> None:
    router.post("/api/token/").mock(return_value=httpx.Response(200, json={"access_token": _jwt()}))


@respx.mock
def test_list_all(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    respx.get("/api/people/").mock(
        return_value=httpx.Response(
            200,
            json=[{"_class": "Person", "handle": "h1", "gramps_id": "I0001"}],
        )
    )
    people = client.list_all(Person)
    assert len(people) == 1
    assert people[0].gramps_id == "I0001"


@respx.mock
def test_get_no_trailing_slash(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    route = respx.get("/api/people/h1").mock(
        return_value=httpx.Response(200, json={"_class": "Person", "handle": "h1"})
    )
    person = client.get(Person, "h1")
    assert person.handle == "h1"
    assert route.called


@respx.mock
def test_update_put_path(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    respx.get("/api/people/h1").mock(return_value=httpx.Response(200, json={"_class": "Person", "handle": "h1"}))
    put = respx.put("/api/people/h1").mock(return_value=httpx.Response(200, json={}))
    person = client.get(Person, "h1")
    client.update(person)
    assert put.called


@respx.mock
def test_create_returns_handle(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    respx.post("/api/families/").mock(return_value=httpx.Response(201, json={"handle": "newfam"}))
    assert client.create(Family()) == "newfam"


@respx.mock
def test_create_list_response(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    respx.post("/api/events/").mock(return_value=httpx.Response(201, json=[{"handle": "ev1"}]))
    assert client.create(Event(type="Birth")) == "ev1"


@respx.mock
def test_delete(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    route = respx.delete("/api/events/ev1").mock(return_value=httpx.Response(200, json={}))
    client.delete(Event, "ev1")
    assert route.called


@respx.mock
def test_search(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    respx.get("/api/search/").mock(
        return_value=httpx.Response(200, json=[{"handle": "x", "object_type": "person"}])
    )
    results = client.search("smith")
    assert results[0]["object_type"] == "person"


@respx.mock
def test_relation(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    respx.get("/api/relations/h1/h2").mock(
        return_value=httpx.Response(200, json={"relationship_string": "second cousin"})
    )
    rel = client.relation("h1", "h2")
    assert rel["relationship_string"] == "second cousin"


@respx.mock
def test_api_error_on_bad_status(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    respx.get("/api/people/missing").mock(return_value=httpx.Response(404, text="nope"))
    with pytest.raises(ApiError) as exc:
        client.get(Person, "missing")
    assert exc.value.status == 404


@respx.mock
def test_token_failure_raises(config: Config) -> None:
    respx.post("/api/token/").mock(return_value=httpx.Response(403, text="bad creds"))
    with pytest.raises(ApiError):
        GrampsClient(config).list_all(Person)


@respx.mock
def test_context_manager_closes(config: Config) -> None:
    _mock_token(respx.mock)
    respx.get("/api/families/").mock(return_value=httpx.Response(200, json=[]))
    with GrampsClient(config) as c:
        assert c.list_all(Family) == []


@respx.mock
def test_create_note_and_source(client: GrampsClient) -> None:
    _mock_token(respx.mock)
    respx.post("/api/notes/").mock(return_value=httpx.Response(201, json={"handle": "n1"}))
    respx.post("/api/sources/").mock(return_value=httpx.Response(201, json={"handle": "s1"}))
    assert client.create(Note()) == "n1"
    assert client.create(Source(title="X")) == "s1"
