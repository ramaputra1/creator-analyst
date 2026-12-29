"""Non-secret settings, stored as JSON per key in the `settings` table (BLUEPRINT section 5.4).

Secrets never go here; they live in the OS keychain through secrets.py.
"""

from __future__ import annotations

import copy
import json
import logging
import sqlite3
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from analyst import db, paths

log = logging.getLogger(__name__)

HHMM = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
NonEmpty = Annotated[str, Field(min_length=1, max_length=200)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Weekly(_Model):
    day: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    time: HHMM


class Targets(_Model):
    yt_watch_hours_12m: float = Field(gt=0)
    yt_subscribers: int = Field(gt=0)


class AlertRules(_Model):
    spike_x_median: float = Field(gt=1)
    drop_x_median: float = Field(gt=0, lt=1)
    min_daily_views: int = Field(ge=0)


class AccountProfile(BaseModel):
    model_config = ConfigDict(extra="allow")  # free-form extras such as target_country
    platform: Literal["youtube", "instagram", "facebook", "tiktok"]
    name: str = ""
    goal: str = ""
    niche: str = ""


class OutcomeRules(_Model):
    min_views: int = Field(ge=0)
    threshold_pct: float = Field(gt=0)


DeviceName = Annotated[str, Field(min_length=1, max_length=60)]


class Away(_Model):
    """Another computer is the home (BLUEPRINT 25.2)."""
    device_name: DeviceName
    since: str
    was_home: bool


# Key -> type used to validate values written with set().
TYPES: dict[str, Any] = {
    "general.timezone": Annotated[str, Field(min_length=1, max_length=64)],
    "general.owner": NonEmpty,
    "general.language": NonEmpty,
    "general.welcome_done": bool,
    "schedule.collect": HHMM,
    "schedule.alerts": HHMM,
    "schedule.weekly": Weekly,
    "schedule.paused": bool,
    "schedule.collect_on_open": bool,
    "ai.provider": Literal["anthropic", "claude_code", "openai", "gemini", "ollama"],
    "ai.model_report": NonEmpty,
    "ai.model_chat": NonEmpty,
    "ai.effort": NonEmpty,
    "ai.monthly_budget_usd": Annotated[float, Field(ge=0)],
    "ai.chat_refresh_minutes": Annotated[int, Field(ge=0, le=1440)],
    "ai.ollama_url": NonEmpty,
    "ai.custom_prices": dict[str, dict[str, float]],
    "targets": Targets,
    "alerts": AlertRules,
    "profile.accounts": list[AccountProfile],
    "telegram.chat_id": str | None,
    "facebook.app_id": Annotated[str, Field(pattern=r"^\d{5,25}$")] | None,
    "facebook.page_id": Annotated[str, Field(pattern=r"^\d{5,25}$")] | None,
    "tiktok.client_key": Annotated[str, Field(min_length=4, max_length=64)] | None,
    "cache.meta_metrics": dict[str, list[str]],
    "outcomes": OutcomeRules,
    "youtube.reporting_jobs": list[str],
    "youtube.playlists": list[dict[str, str]],
    "cloud.consent_at": str | None,
    "cloud.enabled": bool,
    "cloud.account": str | None,
    "cloud.state": dict[str, Any],
    "cloud.consent_version": Annotated[int, Field(ge=0)],
    "device.id": Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")] | None,
    "device.name": DeviceName | None,
    "device.away": Away | None,
}

# Written only by the cloud code (consent, sign-in, sync, move), never through PUT /api/settings
# (BLUEPRINT 24.2, 25). They also stay on this computer: the data copy and a move leave them out.
INTERNAL = frozenset({"cloud.consent_at", "cloud.enabled", "cloud.account", "cloud.state", "cloud.consent_version",
                      "device.id", "device.name", "device.away"})

DEFAULTS: dict[str, Any] = {
    "general.timezone": "auto",
    "general.owner": "Rama",
    "general.language": "English",
    "general.welcome_done": False,
    "schedule.collect": "06:00",
    "schedule.alerts": "06:30",
    "schedule.weekly": {"day": "mon", "time": "07:00"},
    "schedule.paused": False,
    "schedule.collect_on_open": False,
    "ai.provider": "anthropic",
    "ai.model_report": "claude-opus-5-5",
    "ai.model_chat": "claude-opus-5-5",
    "ai.effort": "high",
    "ai.monthly_budget_usd": 5.0,
    "ai.chat_refresh_minutes": 15,  # Ask AI collects new data first when the last collection is older; 0 = never
    "ai.ollama_url": "http://127.0.0.1:11434",
    "ai.custom_prices": {},
    "targets": {"yt_watch_hours_12m": 4000, "yt_subscribers": 1000},
    "alerts": {"spike_x_median": 3.0, "drop_x_median": 0.3, "min_daily_views": 50},
    "profile.accounts": [{
        "platform": "youtube",
        "name": "Sleep story channel",
        "goal": "YouTube monetization (ads), US target audience",
        "niche": "Bible sleep stories, calm 1-3 hour narration, candlelit oil painting style",
    }],
    "telegram.chat_id": None,
    "facebook.app_id": None,
    "facebook.page_id": None,
    "tiktok.client_key": None,
    "cache.meta_metrics": {},
    "outcomes": {"min_views": 200, "threshold_pct": 10},
    "youtube.reporting_jobs": [],
    "youtube.playlists": [],
    "cloud.consent_at": None,
    "cloud.enabled": False,
    "cloud.account": None,
    "cloud.state": {},
    "cloud.consent_version": 0,
    "device.id": None,
    "device.name": None,
    "device.away": None,
}

_ADAPTERS = {key: TypeAdapter(typ) for key, typ in TYPES.items()}


def validate(key: str, value: Any) -> Any:
    """Return the value in its stored (JSON-ready) form. Raises KeyError or ValueError."""
    if key not in TYPES:
        raise KeyError(f"Unknown setting: {key}")
    adapter = _ADAPTERS[key]
    try:
        stored = adapter.dump_python(adapter.validate_python(value), mode="json")
    except ValidationError as e:
        raise ValueError(f"Invalid value for {key}: {e.errors()[0]['msg']}") from None
    if key == "general.timezone" and stored != "auto":
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(stored)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"Unknown time zone: {stored}") from None
    return stored


def get(conn: sqlite3.Connection, key: str) -> Any:
    if key not in TYPES:
        raise KeyError(f"Unknown setting: {key}")
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else copy.deepcopy(DEFAULTS[key])


def set(conn: sqlite3.Connection, key: str, value: Any) -> Any:  # name from the BLUEPRINT, shadows the builtin here
    stored = validate(key, value)
    db.upsert(conn, "settings", {"key": key, "value": json.dumps(stored), "updated_at": db.now()})
    conn.commit()
    return stored


def all(conn: sqlite3.Connection) -> dict[str, Any]:  # name from the BLUEPRINT, shadows the builtin here
    """Every setting: stored values over the defaults. This dict is the `config` the engine passes around."""
    out = copy.deepcopy(DEFAULTS)
    for row in conn.execute("SELECT key, value FROM settings"):
        if row["key"] in TYPES:
            out[row["key"]] = json.loads(row["value"])
    return out


# ---- one-time import of the old config.yaml ---------------------------------
def _from_legacy(cfg: dict) -> dict[str, Any]:
    """Map the old config.yaml layout to settings keys. Unknown keys are ignored."""
    out: dict[str, Any] = {}
    simple = {"owner": "general.owner", "report_language": "general.language", "timezone": "general.timezone",
              "accounts": "profile.accounts", "alert_thresholds": "alerts"}
    for old, new in simple.items():
        if cfg.get(old) is not None:
            out[new] = cfg[old]
    targets = cfg.get("targets") or {}
    if targets:
        out["targets"] = {
            "yt_watch_hours_12m": targets.get("youtube_watch_hours_12_months", DEFAULTS["targets"]["yt_watch_hours_12m"]),
            "yt_subscribers": targets.get("youtube_subscribers", DEFAULTS["targets"]["yt_subscribers"]),
        }
    if isinstance(out.get("alerts"), dict):
        out["alerts"] = DEFAULTS["alerts"] | out["alerts"]
    report = cfg.get("report") or {}
    if report.get("model"):
        out["ai.model_report"] = report["model"]
    if report.get("effort"):
        out["ai.effort"] = report["effort"]
    return out


def import_legacy_config(conn: sqlite3.Connection, path: Path | None = None) -> list[str]:
    """Import config.yaml once: only while the settings table is still empty. Returns the imported keys."""
    path = path or paths.legacy_config_path()
    if not path.exists() or conn.execute("SELECT 1 FROM settings LIMIT 1").fetchone():
        return []
    cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    imported = []
    for key, value in _from_legacy(cfg).items():
        try:
            set(conn, key, value)
            imported.append(key)
        except ValueError as e:
            log.warning("config.yaml: %s skipped (%s)", key, e)
    if imported:
        log.info("Imported %d setting(s) from %s", len(imported), path.name)
    return imported
