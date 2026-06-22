"""Tests for configuration loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from gramps_cli.config import Config, ConfigError, default_config_path, load_config


def test_env_overrides_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text(
        'host = "http://file.local"\nusername = "fileuser"\npassword = "filepw"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("GRAMPS_HOST", "http://env.local")
    monkeypatch.delenv("GRAMPS_USER", raising=False)
    monkeypatch.delenv("GRAMPS_PASSWORD", raising=False)

    cfg = load_config(cfg_file)

    assert cfg.host == "http://env.local"  # env wins
    assert cfg.username == "fileuser"  # falls back to file
    assert cfg.password == "filepw"


def test_missing_fields_raise(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("GRAMPS_HOST", "GRAMPS_USER", "GRAMPS_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(ConfigError, match="Missing config"):
        load_config(tmp_path / "absent.toml")


def test_host_trailing_slash_stripped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GRAMPS_HOST", "http://x.local/")
    monkeypatch.setenv("GRAMPS_USER", "u")
    monkeypatch.setenv("GRAMPS_PASSWORD", "p")
    assert load_config(Path("nonexistent")).host == "http://x.local"


def test_redacted_masks_password() -> None:
    cfg = Config(host="h", username="u", password="topsecret")
    assert cfg.redacted()["password"] == "***"
    assert "topsecret" not in str(cfg.redacted())


def test_default_config_path_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GRAMPS_CLI_CONFIG", "/custom/path.toml")
    assert default_config_path() == Path("/custom/path.toml")
