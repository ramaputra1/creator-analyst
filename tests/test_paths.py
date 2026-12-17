import sys

from analyst import paths


def test_data_dir_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_DATA_DIR", str(tmp_path / "With Space"))
    assert paths.data_dir() == tmp_path / "With Space"
    assert paths.db_path() == tmp_path / "With Space" / "analyst.db"
    assert paths.logs_dir() == tmp_path / "With Space" / "logs"
    assert paths.backups_dir() == tmp_path / "With Space" / "backups"
    assert paths.sample_db_path() == tmp_path / "With Space" / "sample.db"


def test_data_dir_default_is_repo_data(monkeypatch):
    monkeypatch.delenv("ANALYST_DATA_DIR")
    assert paths.data_dir() == paths.REPO_ROOT / "data"


def test_db_override(tmp_path, monkeypatch):
    monkeypatch.setenv("ANALYST_DB", str(tmp_path / "x.db"))
    assert paths.db_path() == tmp_path / "x.db"


def test_static_dir(tmp_path, monkeypatch):
    monkeypatch.delenv("ANALYST_STATIC", raising=False)
    assert paths.static_dir() == paths.REPO_ROOT / "web" / "dist"
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.static_dir() == tmp_path / "web_dist"
