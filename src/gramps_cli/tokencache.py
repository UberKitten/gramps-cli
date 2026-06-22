"""On-disk JWT cache so back-to-back CLI invocations reuse one token.

Gramps Web rate-limits the ``/api/token/`` endpoint, so re-authenticating on
every command quickly hits HTTP 429. We cache the access token (keyed by host
and username) in a user-private file and reuse it until it is near expiry.

A JWT's payload carries an ``exp`` claim (Unix seconds). We decode it without
verification (we are not validating the token, just reading its expiry) and
treat it as expired a minute early to avoid races.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
from pathlib import Path
import time
from typing import cast


def _cache_dir() -> Path:
    return Path.home() / ".cache" / "gramps-cli"


def _cache_file(host: str, username: str) -> Path:
    key = hashlib.sha256(f"{host}|{username}".encode()).hexdigest()[:16]
    return _cache_dir() / f"token-{key}.txt"


def _decode_exp(token: str) -> int:
    """Return the JWT ``exp`` claim (Unix seconds), or 0 if unreadable."""
    parts = token.split(".")
    if len(parts) != 3:  # noqa: PLR2004 - JWT always has 3 segments
        return 0
    payload = parts[1]
    padding = "=" * (-len(payload) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload + padding)
        claims = cast("object", json.loads(decoded))
    except (binascii.Error, ValueError):
        return 0
    if not isinstance(claims, dict):
        return 0
    exp: object = cast("dict[str, object]", claims).get("exp", 0)
    return int(exp) if isinstance(exp, (int, float)) else 0


def load(host: str, username: str, *, skew: int = 60) -> str | None:
    """Return a cached, non-expired token, or None."""
    path = _cache_file(host, username)
    if not path.is_file():
        return None
    token = path.read_text(encoding="utf-8").strip()
    if not token:
        return None
    exp = _decode_exp(token)
    if exp and exp - skew <= int(time.time()):
        return None
    return token


def store(host: str, username: str, token: str) -> None:
    """Persist a token to the user-private cache (mode 0600)."""
    path = _cache_file(host, username)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    path.chmod(0o600)
