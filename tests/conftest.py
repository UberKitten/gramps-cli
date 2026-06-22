"""Shared fixtures for gramps-cli tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from gramps_cli import tokencache
from gramps_cli.config import Config


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Config:
    """A config pointing at a fake host.

    Also redirects the token cache to a per-test temp dir so tests never
    share cached tokens. Every test depends on ``config`` (directly or via
    the ``editor`` fixture), so this keeps the cache isolated without an
    autouse fixture.
    """
    monkeypatch.setattr(tokencache, "_cache_dir", lambda: tmp_path)
    return Config(host="http://test.local", username="tester", password="secret")
