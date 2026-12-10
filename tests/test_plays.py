from sqlalchemy import select

from sonus import db
from sonus.services.catalog import Catalog
from sonus.services.plays import PlayWriter, is_skip, parse_ts

FIELDS = dict(ms_played=200_000, platform="windows", country="IN", reason_start="clickrow", reason_end="trackdone",
              shuffle=False, skipped=False, offline=False, incognito=False)


def _track(conn):
    cat = Catalog(conn)
    return cat.track("t1", "Song", cat.artist("Artist"))


def _plays(conn):
    return conn.execute(select(db.plays).order_by(db.plays.c.played_at)).all()


def test_parse_ts_handles_both_precisions():
    assert parse_ts("2026-12-08T12:09:30.722Z") - parse_ts("2026-12-08T12:09:30Z") == 722


def test_live_duplicates_within_window_are_ignored(conn):
    tid = _track(conn)
    w = PlayWriter(conn, 1)
    w.add_live(tid, parse_ts("2026-12-08T12:09:30.722Z"), 180_000)
    w.add_live(tid, parse_ts("2026-12-08T12:09:32.100Z"), 180_000)
    w.flush()
    assert len(_plays(conn)) == 1
    assert _plays(conn)[0].ms_played == 180_000 and _plays(conn)[0].ms_estimated


def test_archive_upgrades_live_play_instead_of_duplicating(conn):
    tid = _track(conn)
    w = PlayWriter(conn, 1)
    w.add_live(tid, parse_ts("2026-12-08T12:09:30.722Z"), 180_000)
    w.flush()
    w = PlayWriter(conn, 1)
    assert w.add_archive(tid, parse_ts("2026-12-08T12:09:29Z"), FIELDS) == "merged"
    w.flush()
    rows = _plays(conn)
    assert len(rows) == 1
    assert rows[0].source == "archive" and rows[0].ms_played == 200_000 and not rows[0].ms_estimated
    assert rows[0].platform == "windows"


def test_reimporting_the_same_archive_adds_nothing(conn):
    tid = _track(conn)
    for _ in range(2):
        w = PlayWriter(conn, 1)
        w.add_archive(tid, parse_ts("2026-01-01T10:00:00Z"), FIELDS)
        w.add_archive(tid, parse_ts("2026-01-01T10:00:02Z"), FIELDS)  # a real quick replay
        w.flush()
    assert len(_plays(conn)) == 2


def test_plays_are_per_user(conn):
    conn.execute(db.users.insert().values(id=2, spotify_id="u2", created_at=0))
    tid = _track(conn)
    for uid in (1, 2):
        w = PlayWriter(conn, uid)
        w.add_live(tid, parse_ts("2026-12-08T12:00:00Z"), 1000)
        w.flush()
    assert len(_plays(conn)) == 2


def test_skip_rule():
    assert is_skip(True, "trackdone", 100_000) is True
    assert is_skip(False, "fwdbtn", 5_000) is True
    assert is_skip(False, "fwdbtn", 120_000) is False
    assert is_skip(None, None, 0) is None
