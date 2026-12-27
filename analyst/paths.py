"""Folder locations. Every path the engine uses (DB, logs, backups, static UI) comes from here.

The data folder is set by the Tauri shell through ANALYST_DATA_DIR. Without it (dev mode) the
repo's ./data folder is used. Values are read on every call so tests can change them with env vars.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_ID = "com.rama.socialanalyst"
REPO_ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    env = os.environ.get("ANALYST_DATA_DIR")
    return Path(env).expanduser() if env else REPO_ROOT / "data"


def db_path() -> Path:
    """ANALYST_DB overrides the database file (used by `--db` and the tests)."""
    env = os.environ.get("ANALYST_DB")
    return Path(env).expanduser() if env else data_dir() / "analyst.db"


def sample_db_path() -> Path:
    return data_dir() / "sample.db"


def logs_dir() -> Path:
    return data_dir() / "logs"


def backups_dir() -> Path:
    return data_dir() / "backups"


def work_dir() -> Path:
    """Temporary files of the cloud data copy and a move (inside the data folder: macOS clears the
    system temp folder of a running app after a few days)."""
    path = data_dir() / "work"
    path.mkdir(parents=True, exist_ok=True)
    return path


def thumbnails_dir() -> Path:
    """Uploaded thumbnails and the old ones saved before a change (so Revert can put them back)."""
    path = data_dir() / "thumbnails"
    path.mkdir(parents=True, exist_ok=True)
    return path


def legacy_config_path() -> Path:
    """config.yaml from the old server mode. Imported once into settings, see settings.py."""
    env = os.environ.get("ANALYST_CONFIG")
    return Path(env).expanduser() if env else REPO_ROOT / "config.yaml"


def static_dir() -> Path:
    """The React build. PyInstaller bundles it as web_dist; in dev it is web/dist."""
    env = os.environ.get("ANALYST_STATIC")
    if env:
        return Path(env).expanduser()
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        return Path(bundle) / "web_dist"
    return REPO_ROOT / "web" / "dist"
