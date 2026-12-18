"""Atomic JSON configuration storage for CmdForge."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from cmdforge.models import AppConfig


def get_config_dir() -> Path:
    """Return the configuration directory, honoring CMDFORGE_CONFIG_DIR or XDG_CONFIG_HOME."""
    override = os.environ.get("CMDFORGE_CONFIG_DIR")
    if override:
        return Path(os.path.expandvars(override)).expanduser()
    xdg_config = os.environ.get("XDG_CONFIG_HOME", "~/.config")
    return Path(os.path.expandvars(xdg_config)).expanduser() / "cmdforge"


def get_config_path(config_dir: Path | None = None) -> Path:
    """Return the path to config.json."""
    base = config_dir if config_dir is not None else get_config_dir()
    return base / "config.json"


def load_config(config_dir: Path | None = None) -> AppConfig:
    """Load AppConfig from disk, returning defaults if not yet created."""
    path = get_config_path(config_dir)
    if not path.exists():
        return AppConfig()
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        return AppConfig()
    return AppConfig.from_dict(data)


def save_config(config: AppConfig, config_dir: Path | None = None) -> Path:
    """Atomically write AppConfig to disk."""
    path = get_config_path(config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(config.to_dict(), indent=2) + "\n"

    fd, tmp_name = tempfile.mkstemp(
        prefix=".config-", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return path
