"""Tests for the JWT token cache."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import time

import pytest

from gramps_cli import tokencache


@pytest.fixture(name="_cache_in_tmp")
def _cache_in_tmp(  # pyright: ignore[reportUnusedFunction]
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tokencache, "_cache_dir", lambda: tmp_path)


pytestmark = pytest.mark.usefixtures("_cache_in_tmp")


def _make_jwt(exp: int) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


def test_store_and_load_roundtrip() -> None:
    token = _make_jwt(int(time.time()) + 3600)
    tokencache.store("http://h", "u", token)
    assert tokencache.load("http://h", "u") == token


def test_expired_token_returns_none() -> None:
    token = _make_jwt(int(time.time()) - 10)
    tokencache.store("http://h", "u", token)
    assert tokencache.load("http://h", "u") is None


def test_missing_token_returns_none() -> None:
    assert tokencache.load("http://nope", "nobody") is None


def test_malformed_token_has_zero_exp() -> None:
    tokencache.store("http://h", "u", "not-a-jwt")
    # exp decodes to 0 -> treated as non-expiring (0 is falsy in the guard)
    assert tokencache.load("http://h", "u") == "not-a-jwt"


def test_different_users_isolated() -> None:
    tokencache.store("http://h", "alice", _make_jwt(int(time.time()) + 3600))
    assert tokencache.load("http://h", "bob") is None
