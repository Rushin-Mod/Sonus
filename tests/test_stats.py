from sonus.services import stats
from sonus.services.catalog import Catalog
from sonus.services.plays import PlayWriter, parse_ts

F = dict(ms_played=60_000, platform="android", country="IN", reason_start=None, reason_end="trackdone",
         shuffle=True, skipped=False, offline=False, incognito=False)


def test_days_follow_the_users_time_zone(conn):
    cat = Catalog(conn)
    tid = cat.track("t1", "Song", cat.artist("Artist"))
    w = PlayWriter(conn, 1)
    # 20:00 UTC on 1 Jan is 01:30 on 2 Jan in India.
    w.add_archive(tid, parse_ts("2026-01-01T20:00:00Z"), F)
    w.flush()
    conn.commit()
    india = stats.make_range("Asia/Kolkata", "2026-01-02", "2026-01-02")
    utc = stats.make_range("UTC", "2026-01-02", "2026-01-02")
    assert stats.summary(1, india)["plays"] == 1
    assert stats.summary(1, utc)["plays"] == 0
    assert stats.patterns(1, india)["heatmap"]["plays"][4][1] == 1  # Friday 1 AM


def test_bad_dates_are_rejected():
    import pytest

    with pytest.raises(ValueError):
        stats.make_range("UTC", "2026-02-30", None)
    with pytest.raises(ValueError):
        stats.make_range("UTC", "2026-03-01", "2026-02-01")


def test_daily_backup(tmp_path, monkeypatch):
    import sqlite3

    from sonus.config import settings
    from sonus.services import backup

    db_file = tmp_path / "sonus.db"
    sqlite3.connect(db_file).execute("create table t(x)").connection.commit()
    monkeypatch.setattr(settings.__class__, "database_url", property(lambda self: f"sqlite:///{db_file.as_posix()}"), raising=False)
    object.__setattr__(settings, "data_dir", tmp_path)
    (tmp_path / "backups").mkdir()
    (tmp_path / "backups" / "sonus-2000-01-01.db").write_bytes(b"old")
    made = backup.daily_backup()
    assert made and made.exists()
    assert not (tmp_path / "backups" / "sonus-2000-01-01.db").exists()
