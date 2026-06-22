"""Configuration loading for gramps-cli.

Reads connection settings from (in priority order):
1. Environment variables: ``GRAMPS_HOST``, ``GRAMPS_USER``, ``GRAMPS_PASSWORD``.
2. A TOML config file at ``$GRAMPS_CLI_CONFIG`` or ``~/.config/gramps-cli/config.toml``.

The password is read directly into the client and used only to obtain a JWT.
It is never logged or echoed.
"""

from __future__ import annotations

import os
from pathlib import Path
import tomllib

from pydantic import BaseModel, Field


class ConfigError(RuntimeError):
    """Raised when configuration is missing or invalid."""


class Config(BaseModel):
    """Resolved connection configuration."""

    host: str = Field(description="Base URL of the Gramps Web instance, e.g. https://gramps.example.com")
    username: str = Field(description="Gramps Web account username")
    password: str = Field(description="Gramps Web account password (used only to obtain a JWT)")

    def redacted(self) -> dict[str, str]:
        """Return a dict safe for logging (password masked)."""
        return {"host": self.host, "username": self.username, "password": "***"}


def default_config_path() -> Path:
    """Return the default config file location, honoring ``GRAMPS_CLI_CONFIG``."""
    override = os.environ.get("GRAMPS_CLI_CONFIG")
    if override:
        return Path(override)
    return Path.home() / ".config" / "gramps-cli" / "config.toml"


def _load_file(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)


def load_config(path: Path | None = None) -> Config:
    """Load configuration from environment and/or the TOML file.

    Environment variables take precedence over the file. Raises
    :class:`ConfigError` if any required field is missing.
    """
    file_data = _load_file(path or default_config_path())

    host = os.environ.get("GRAMPS_HOST") or _as_str(file_data.get("host"))
    username = os.environ.get("GRAMPS_USER") or _as_str(file_data.get("username"))
    password = os.environ.get("GRAMPS_PASSWORD") or _as_str(file_data.get("password"))

    missing = [name for name, value in (("host", host), ("username", username), ("password", password)) if not value]
    if missing:
        raise ConfigError(
            "Missing config: "
            + ", ".join(missing)
            + ". Set them in "
            + str(path or default_config_path())
            + " or via GRAMPS_HOST / GRAMPS_USER / GRAMPS_PASSWORD."
        )

    return Config(host=host.rstrip("/"), username=username, password=password)


def _as_str(value: object) -> str:
    """Coerce a TOML scalar to a stripped string (empty if absent)."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)
