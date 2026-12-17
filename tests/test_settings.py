import pytest

from analyst import db, settings


@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "s.db")


def test_defaults(conn):
    assert settings.get(conn, "general.language") == "English"
    assert settings.get(conn, "schedule.weekly") == {"day": "mon", "time": "07:00"}
    assert set(settings.all(conn)) == set(settings.DEFAULTS)


def test_defaults_are_valid():
    for key, value in settings.DEFAULTS.items():
        assert settings.validate(key, value) == value, key


def test_set_and_get(conn):
    settings.set(conn, "schedule.collect", "05:15")
    settings.set(conn, "targets", {"yt_watch_hours_12m": 3000, "yt_subscribers": 500})
    assert settings.get(conn, "schedule.collect") == "05:15"
    assert settings.all(conn)["targets"]["yt_subscribers"] == 500


def test_default_not_shared_between_calls(conn):
    settings.get(conn, "profile.accounts").append({"platform": "tiktok"})
    assert len(settings.get(conn, "profile.accounts")) == 1


@pytest.mark.parametrize(("key", "value"), [
    ("schedule.collect", "25:00"),
    ("schedule.weekly", {"day": "someday", "time": "07:00"}),
    ("ai.provider", "skynet"),
    ("ai.monthly_budget_usd", -1),
    ("targets", {"yt_watch_hours_12m": 4000}),
    ("alerts", {"spike_x_median": 3, "drop_x_median": 0.3, "min_daily_views": 50, "extra": 1}),
    ("profile.accounts", [{"platform": "myspace"}]),
])
def test_invalid_values_rejected(conn, key, value):
    with pytest.raises(ValueError):
        settings.set(conn, key, value)


def test_unknown_key(conn):
    with pytest.raises(KeyError):
        settings.set(conn, "general.colour", "red")
    with pytest.raises(KeyError):
        settings.get(conn, "general.colour")


def test_legacy_config_imported_once(conn, tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("""
owner: Sam
report_language: Indonesian
timezone: Asia/Jakarta
accounts:
  - platform: youtube
    name: Test channel
targets:
  youtube_watch_hours_12_months: 3500
alert_thresholds:
  spike_x_median: 4.0
report:
  effort: medium
unknown_key: ignored
""")
    imported = settings.import_legacy_config(conn, cfg)
    assert set(imported) == {"general.owner", "general.language", "general.timezone", "profile.accounts",
                             "targets", "alerts", "ai.effort"}
    s = settings.all(conn)
    assert s["general.owner"] == "Sam" and s["general.language"] == "Indonesian"
    assert s["targets"] == {"yt_watch_hours_12m": 3500, "yt_subscribers": 1000}
    assert s["alerts"]["spike_x_median"] == 4.0 and s["alerts"]["min_daily_views"] == 50
    # Once settings exist, config.yaml is never read again.
    cfg.write_text("owner: Someone else\n")
    assert settings.import_legacy_config(conn, cfg) == []
    assert settings.get(conn, "general.owner") == "Sam"


def test_legacy_config_bad_value_skipped(conn, tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text("owner: Sam\nalert_thresholds:\n  drop_x_median: 5\n")
    assert settings.import_legacy_config(conn, cfg) == ["general.owner"]


def test_no_legacy_config(conn, tmp_path):
    assert settings.import_legacy_config(conn, tmp_path / "missing.yaml") == []
