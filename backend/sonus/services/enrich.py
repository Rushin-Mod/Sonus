"""Artwork and track lengths, fetched lazily in the background.

Archive imports only carry names and track ids. When a page shows a track
or artist without artwork, Sonus queues it here and fills it in from the
Web API, one request at a time (the batch endpoints were removed from
Development Mode in February 2026), and caches it for good.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import unicodedata

from sqlalchemy import func, select, update

from .. import db
from ..spotify.client import SpotifyAuthError, SpotifyClient, SpotifyError, pick_images

log = logging.getLogger("sonus.enrich")

PAUSE_BETWEEN_CALLS = 0.15
RETRY_FAILED_AFTER_MS = 7 * 24 * 3600 * 1000

_queue: "queue.Queue[tuple[str, int, int]]" = queue.Queue()
_pending: set[tuple[str, int]] = set()
_pending_lock = threading.Lock()
_worker: threading.Thread | None = None


def _norm(name: str | None) -> str:
    return unicodedata.normalize("NFKC", name or "").casefold().strip()


def request(user_id: int, track_ids: list[int] = (), artist_ids: list[int] = ()) -> int:
    """Queue items for enrichment using this user's Spotify sign-in. Returns how many were queued."""
    queued = 0
    with _pending_lock:
        for kind, ids in (("track", track_ids), ("artist", artist_ids)):
            for item_id in ids:
                if (kind, item_id) not in _pending:
                    _pending.add((kind, item_id))
                    _queue.put((kind, item_id, user_id))
                    queued += 1
    if queued:
        _ensure_worker()
    return queued


def pending_count() -> int:
    with _pending_lock:
        return len(_pending)


def _ensure_worker() -> None:
    global _worker
    if _worker and _worker.is_alive():
        return
    _worker = threading.Thread(target=_run, name="sonus-enrich", daemon=True)
    _worker.start()


def _run() -> None:
    blocked_users: dict[int, float] = {}
    while True:
        kind, item_id, user_id = _queue.get()
        try:
            if blocked_users.get(user_id, 0) > time.time():
                continue
            client = SpotifyClient(user_id)
            if kind == "track":
                enrich_track(client, item_id)
            else:
                enrich_artist(client, item_id)
            time.sleep(PAUSE_BETWEEN_CALLS)
        except SpotifyAuthError:
            blocked_users[user_id] = time.time() + 600
        except SpotifyError as exc:
            if exc.status == 429:
                blocked_users[user_id] = time.time() + (exc.retry_after or 60)
            log.info("Enrichment of %s %s failed: %s", kind, item_id, exc)
            _mark_tried(kind, item_id)
        except Exception:  # never let the worker die
            log.exception("Enrichment of %s %s crashed", kind, item_id)
        finally:
            with _pending_lock:
                _pending.discard((kind, item_id))


def _mark_tried(kind: str, item_id: int) -> None:
    table = db.tracks if kind == "track" else db.artists
    with db.connect() as conn:
        conn.execute(update(table).where(table.c.id == item_id).values(enriched_at=db.now_ms()))


def enrich_track(client: SpotifyClient, track_id: int) -> None:
    t, a = db.tracks, db.artists
    with db.connect() as conn:
        row = conn.execute(
            select(t.c.spotify_id, t.c.image_url, t.c.duration_ms, t.c.artist_id, a.c.name.label("artist_name"), a.c.spotify_id.label("artist_sid"))
            .join(a, a.c.id == t.c.artist_id)
            .where(t.c.id == track_id)
        ).first()
    if row is None or (row.image_url and row.duration_ms and row.artist_sid):
        return
    data = client.track(row.spotify_id)
    album = data.get("album") or {}
    large, small = pick_images(album.get("images"))
    with db.connect() as conn:
        conn.execute(
            update(t)
            .where(t.c.id == track_id)
            .values(
                image_url=large or row.image_url,
                image_url_small=small,
                duration_ms=data.get("duration_ms") or row.duration_ms,
                album_spotify_id=album.get("id"),
                enriched_at=db.now_ms(),
            )
        )
        if data.get("duration_ms"):
            fill_estimated_durations(conn, track_id, data["duration_ms"])
        # Archive artists have no Spotify id. Learn it from the track's credits.
        if not row.artist_sid:
            for credit in data.get("artists") or []:
                if _norm(credit.get("name")) == _norm(row.artist_name) and credit.get("id"):
                    taken = conn.execute(select(a.c.id).where(a.c.spotify_id == credit["id"])).first()
                    if taken is None:
                        conn.execute(update(a).where(a.c.id == row.artist_id).values(spotify_id=credit["id"]))
                    break


def enrich_artist(client: SpotifyClient, artist_id: int) -> None:
    a, t = db.artists, db.tracks
    with db.connect() as conn:
        row = conn.execute(select(a.c.spotify_id, a.c.image_url).where(a.c.id == artist_id)).first()
        if row is None or row.image_url:
            return
        spotify_id = row.spotify_id
        if not spotify_id:
            # Find the id through one of the artist's tracks.
            track = conn.execute(select(t.c.id).where(t.c.artist_id == artist_id).limit(1)).first()
    if not spotify_id:
        if track is None:
            return
        enrich_track(client, track.id)
        with db.connect() as conn:
            spotify_id = conn.execute(select(a.c.spotify_id).where(a.c.id == artist_id)).scalar()
        if not spotify_id:
            _mark_tried("artist", artist_id)
            return
    data = client.artist(spotify_id)
    large, small = pick_images(data.get("images"))
    with db.connect() as conn:
        conn.execute(update(a).where(a.c.id == artist_id).values(image_url=large, image_url_small=small, enriched_at=db.now_ms()))


def fill_estimated_durations(conn, track_id: int, duration_ms: int) -> int:
    """Live plays stored with 0 ms (Sonus 1 did that) get the track length."""
    p = db.plays
    result = conn.execute(
        update(p)
        .where(p.c.track_id == track_id, p.c.source == "live", p.c.ms_played == 0)
        .values(ms_played=duration_ms, ms_estimated=True)
    )
    return result.rowcount or 0


def needs_enrichment(row_image: str | None, enriched_at: int | None) -> bool:
    if row_image:
        return False
    return enriched_at is None or db.now_ms() - enriched_at > RETRY_FAILED_AFTER_MS


def queue_zero_length_repairs(user_id: int, limit: int = 200) -> int:
    """Queue tracks whose live plays still have ms_played = 0."""
    p, t = db.plays, db.tracks
    with db.connect() as conn:
        ids = [
            r.track_id
            for r in conn.execute(
                select(p.c.track_id)
                .join(t, t.c.id == p.c.track_id)
                .where(p.c.user_id == user_id, p.c.source == "live", p.c.ms_played == 0)
                .group_by(p.c.track_id)
                .having(func.count() > 0)
                .limit(limit)
            )
        ]
    # Tracks that already know their length can be fixed without calling Spotify.
    remaining = []
    with db.connect() as conn:
        for track_id in ids:
            duration = conn.execute(select(t.c.duration_ms).where(t.c.id == track_id)).scalar()
            if duration:
                fill_estimated_durations(conn, track_id, duration)
            else:
                remaining.append(track_id)
    return request(user_id, track_ids=remaining)
