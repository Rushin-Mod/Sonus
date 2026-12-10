"""Live sync from Spotify's recently-played endpoint, plus the scheduler.

Spotify only ever returns your last 50 plays. Anything older that was not
saved is gone from the API (only a new data export brings it back), so
Sonus syncs every user automatically every SYNC_INTERVAL_MINUTES.
"""

from __future__ import annotations

import logging
import threading
from collections import defaultdict

from sqlalchemy import delete, func, insert, select, update

from .. import db
from ..config import settings
from ..spotify.client import SpotifyAuthError, SpotifyClient, SpotifyError
from . import backup, enrich
from .catalog import Catalog
from .plays import DEDUP_WINDOW_MS, PlayWriter, parse_ts

log = logging.getLogger("sonus.sync")

RECENTLY_PLAYED_CAP = 50
_user_locks: defaultdict[int, threading.Lock] = defaultdict(threading.Lock)


def start_run(user_id: int, kind: str, trigger: str) -> int:
    with db.connect() as conn:
        return conn.execute(
            insert(db.sync_runs).values(user_id=user_id, kind=kind, trigger=trigger, status="running", started_at=db.now_ms())
        ).inserted_primary_key[0]


def finish_run(run_id: int, status: str, **values) -> None:
    with db.connect() as conn:
        conn.execute(
            update(db.sync_runs).where(db.sync_runs.c.id == run_id).values(status=status, finished_at=db.now_ms(), **values)
        )


def sync_user(user_id: int, trigger: str = "manual") -> dict:
    lock = _user_locks[user_id]
    if not lock.acquire(blocking=False):
        return {"status": "already_running"}
    run_id = start_run(user_id, "live", trigger)
    try:
        client = SpotifyClient(user_id)
        items = client.recently_played(RECENTLY_PLAYED_CAP).get("items", [])

        stamped = [(parse_ts(i["played_at"]), i) for i in items if i.get("played_at") and i.get("track")]
        oldest = min((ts for ts, _ in stamped), default=None)

        with db.connect() as conn:
            previous_latest = conn.execute(select(func.max(db.plays.c.played_at)).where(db.plays.c.user_id == user_id)).scalar()
            catalog = Catalog(conn)
            writer = PlayWriter(conn, user_id, since_ms=oldest)
            for played_at, item in stamped:
                track_id = catalog.track_from_api(item["track"])
                if track_id is None:
                    writer.counts.skipped += 1
                    continue
                writer.add_live(track_id, played_at, item["track"].get("duration_ms"))
            writer.flush()

        counts = writer.counts
        gap = None
        # A full page whose oldest play is newer than anything stored means
        # plays in between fell out of Spotify's 50-play window.
        if len(items) >= RECENTLY_PLAYED_CAP and previous_latest and oldest and oldest > previous_latest + DEDUP_WINDOW_MS:
            gap = {"from": previous_latest, "to": oldest}
            log.warning("User %s: listening gap between %s and %s", user_id, previous_latest, oldest)

        finish_run(
            run_id,
            "ok",
            received=len(items),
            inserted=counts.inserted,
            duplicates=counts.duplicates,
            merged=counts.filled,
            gap_from=gap and gap["from"],
            gap_to=gap and gap["to"],
            message=None if not gap else "Some plays were missed: Spotify only keeps your last 50.",
        )
        enrich.queue_zero_length_repairs(user_id, limit=50)
        return {"status": "ok", "received": len(items), "inserted": counts.inserted, "duplicates": counts.duplicates, "gap": gap}
    except SpotifyError as exc:
        finish_run(run_id, "error", message=str(exc))
        raise
    except Exception as exc:
        finish_run(run_id, "error", message=f"Unexpected error: {exc}")
        raise
    finally:
        lock.release()


# --- Scheduler -------------------------------------------------------------

_stop = threading.Event()
_thread: threading.Thread | None = None


def _due_users() -> list[int]:
    interval_ms = settings.sync_interval_minutes * 60_000
    u, tk, r = db.users, db.spotify_tokens, db.sync_runs
    last_live = (
        select(r.c.user_id, func.max(r.c.started_at).label("last"))
        .where(r.c.kind == "live")
        .group_by(r.c.user_id)
        .subquery()
    )
    with db.connect() as conn:
        rows = conn.execute(
            select(u.c.id, last_live.c.last)
            .join(tk, tk.c.user_id == u.c.id)
            .outerjoin(last_live, last_live.c.user_id == u.c.id)
            .where(u.c.sync_enabled.is_(True))
        ).all()
    now = db.now_ms()
    return [row.id for row in rows if row.last is None or now - row.last >= interval_ms - 30_000]


def _housekeeping() -> None:
    now = db.now_ms()
    with db.connect() as conn:
        conn.execute(delete(db.sessions).where(db.sessions.c.expires_at < now))
        conn.execute(delete(db.oauth_states).where(db.oauth_states.c.created_at < now - 10 * 60_000))
        # Runs that were "running" when the server stopped.
        conn.execute(
            update(db.sync_runs)
            .where(db.sync_runs.c.status == "running", db.sync_runs.c.started_at < now - 6 * 3600_000)
            .values(status="error", message="Interrupted.", finished_at=now)
        )


def _loop() -> None:
    if _stop.wait(10):
        return
    while not _stop.is_set():
        try:
            _housekeeping()
            try:
                backup.daily_backup()
            except Exception as exc:
                log.warning("Daily backup failed: %s", exc)
            for user_id in _due_users():
                if _stop.is_set():
                    break
                try:
                    result = sync_user(user_id, trigger="schedule")
                    log.info("Scheduled sync for user %s: %s", user_id, result)
                except SpotifyAuthError as exc:
                    log.warning("User %s must sign in again: %s", user_id, exc)
                except Exception as exc:
                    log.warning("Scheduled sync for user %s failed: %s", user_id, exc)
                # Space users out to stay well under Spotify's rate limits.
                _stop.wait(2)
        except Exception:
            log.exception("Scheduler pass failed")
        _stop.wait(60)


def start_scheduler() -> None:
    global _thread
    if settings.sync_interval_minutes <= 0 or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="sonus-scheduler", daemon=True)
    _thread.start()
    log.info("Background sync every %s minutes", settings.sync_interval_minutes)


def stop_scheduler() -> None:
    _stop.set()
