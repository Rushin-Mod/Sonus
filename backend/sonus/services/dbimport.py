"""Import another Sonus database file (sonus.db) into this one.

Two layouts are understood: the current one (a `plays` table) and the
classic single-user one (a `listening_events` table). Source files are only
read, never changed.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from sqlalchemy import func, insert, select, update

from .. import db
from ..security import encrypt
from ..spotify.client import SpotifyClient, SpotifyError, pick_images
from .catalog import Catalog
from .plays import PlayWriter, is_skip, parse_ts
from .sync import finish_run, start_run

log = logging.getLogger("sonus.dbimport")

LIVE_SOURCE = "spotify_recently_played"


def is_classic_db(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
    except sqlite3.Error:
        return False
    return {"listening_events", "tracks", "artists"} <= names


def import_classic(path: Path, echo=print, user_id: int | None = None, run_id: int | None = None) -> dict:
    """Copy a classic-layout database into this one as one user's history.

    Without user_id the history gets a new account that the first sign-in
    claims. With user_id (uploaded on the Data page) it is merged into that
    signed-in account, skipping plays it already has.
    """
    old = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    tables = {r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}

    into_existing = user_id is not None
    if not into_existing:
        with db.connect() as conn:
            user_id = conn.execute(
                insert(db.users).values(spotify_id=None, display_name="Imported history", timezone="UTC", created_at=db.now_ms())
            ).inserted_primary_key[0]
    run_id = run_id or start_run(user_id, "migrate", "import")

    track_images = {}
    if "spotify_track_metadata" in tables:
        for r in old.execute("SELECT * FROM spotify_track_metadata"):
            track_images[r["spotify_track_id"]] = r
    artist_images = {}
    if "spotify_artist_metadata" in tables:
        for r in old.execute("SELECT * FROM spotify_artist_metadata"):
            artist_images[r["spotify_artist_id"]] = r

    with db.connect() as conn:
        catalog = Catalog(conn)
        artist_map: dict[int, int] = {}
        for r in old.execute("SELECT id, name, spotify_artist_id FROM artists"):
            artist_map[r["id"]] = catalog.artist(r["name"], r["spotify_artist_id"])
            meta = artist_images.get(r["spotify_artist_id"]) if r["spotify_artist_id"] else None
            if meta is not None and meta["image_url_large"]:
                conn.execute(
                    update(db.artists)
                    .where(db.artists.c.id == artist_map[r["id"]])
                    .values(image_url=meta["image_url_large"], image_url_small=meta["image_url_medium"] or meta["image_url_large"], enriched_at=db.now_ms())
                )
        echo(f"  {len(artist_map):,} artists")

        track_map: dict[int, int] = {}
        for r in old.execute("SELECT id, spotify_track_id, name, artist_id, album_name FROM tracks"):
            meta = track_images.get(r["spotify_track_id"])
            track_id = catalog.track(
                r["spotify_track_id"],
                r["name"],
                artist_map[r["artist_id"]],
                album_name=r["album_name"] or (meta["album_name"] if meta is not None else None),
                album_spotify_id=meta["album_id"] if meta is not None else None,
            )
            if meta is not None and meta["image_url_large"]:
                conn.execute(
                    update(db.tracks)
                    .where(db.tracks.c.id == track_id)
                    .values(image_url=meta["image_url_large"], image_url_small=meta["image_url_medium"] or meta["image_url_large"], enriched_at=db.now_ms())
                )
            track_map[r["id"]] = track_id
        echo(f"  {len(track_map):,} tracks")

        writer = PlayWriter(conn, user_id)
        # Archive plays first, then live plays, so live duplicates of archive
        # plays are recognised and dropped.
        query = """
            SELECT track_id, played_at, ms_played, platform, country, reason_start, reason_end,
                   shuffle, skipped, offline, incognito_mode, source_file
            FROM listening_events
            ORDER BY CASE WHEN source_file = ? THEN 1 ELSE 0 END, played_at
        """
        for r in old.execute(query, (LIVE_SOURCE,)):
            track_id = track_map.get(r["track_id"])
            if track_id is None:
                continue
            played_at = parse_ts(r["played_at"])
            if r["source_file"] == LIVE_SOURCE:
                writer.add_live(track_id, played_at, r["ms_played"] or None)
            else:
                ms = int(r["ms_played"] or 0)
                writer.add_archive(
                    track_id,
                    played_at,
                    dict(
                        ms_played=ms,
                        platform=r["platform"],
                        country=r["country"],
                        reason_start=r["reason_start"],
                        reason_end=r["reason_end"],
                        shuffle=bool(r["shuffle"]),
                        skipped=is_skip(bool(r["skipped"]), r["reason_end"], ms),
                        offline=bool(r["offline"]),
                        incognito=bool(r["incognito_mode"]),
                    ),
                )
        writer.flush()
        counts = writer.counts
        echo(f"  {counts.inserted:,} plays ({counts.duplicates:,} duplicates dropped)")

    # Carry the Spotify sign-in over so syncing continues without signing in.
    identified = None
    if "spotify_tokens" in tables and not into_existing:
        tok = old.execute("SELECT access_token, refresh_token, expires_at, scope FROM spotify_tokens LIMIT 1").fetchone()
        if tok is not None:
            try:
                expires = parse_ts(tok["expires_at"])
            except ValueError:
                expires = 0
            with db.connect() as conn:
                conn.execute(
                    insert(db.spotify_tokens).values(
                        user_id=user_id,
                        access_token=encrypt(tok["access_token"]),
                        refresh_token=encrypt(tok["refresh_token"]),
                        expires_at=expires,
                        scope=tok["scope"],
                        updated_at=db.now_ms(),
                    )
                )
            try:
                profile = SpotifyClient(user_id).me()
                identified = profile.get("id")
                avatar, _ = pick_images(profile.get("images"))
                with db.connect() as conn:
                    taken = conn.execute(select(func.count()).where(db.users.c.spotify_id == identified)).scalar()
                    if identified and not taken:
                        conn.execute(
                            update(db.users)
                            .where(db.users.c.id == user_id)
                            .values(spotify_id=identified, display_name=profile.get("display_name") or identified, avatar_url=avatar)
                        )
                    else:
                        identified = None
            except (SpotifyError, Exception) as exc:  # offline, revoked, no credentials...
                log.info("Could not identify the migrated account: %s", exc)
                identified = None
    old.close()

    if into_existing:
        pass
    elif identified:
        echo(f"  Linked to Spotify account {identified}")
    else:
        echo("  The history will belong to the first Spotify account that signs in.")

    finish_run(run_id, "ok", received=counts.received, inserted=counts.inserted, duplicates=counts.duplicates,
               message="Imported a Sonus database." if into_existing else f"Imported {path.name}.")
    if not into_existing:
        with db.connect() as conn:
            db.set_meta(conn, "imported_db_from", str(path))
    return {"user_id": user_id, "plays": counts.inserted, "duplicates": counts.duplicates, "spotify_id": identified}


def needs_import(conn) -> bool:
    if db.get_meta(conn, "imported_db_from"):
        return False
    return (conn.execute(select(func.count()).select_from(db.plays)).scalar() or 0) == 0


def is_current_db(path: Path) -> bool:
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
    except sqlite3.Error:
        return False
    return {"plays", "tracks", "artists", "users"} <= names


def merge_current(path: Path, user_id: int, run_id: int) -> dict:
    """Merge the history of another Sonus database (e.g. data/sonus.db from your PC) into this account.

    Takes the account with the most plays in that file.
    """
    old = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    source_user = old.execute("SELECT user_id FROM plays GROUP BY user_id ORDER BY COUNT(*) DESC LIMIT 1").fetchone()
    if source_user is None:
        old.close()
        finish_run(run_id, "ok", message="That database has no plays.")
        return {"plays": 0, "duplicates": 0}
    with db.connect() as conn:
        catalog = Catalog(conn)
        artist_map: dict[int, int] = {}
        for r in old.execute("SELECT id, name, spotify_id, image_url, image_url_small FROM artists"):
            artist_map[r["id"]] = catalog.artist(r["name"], r["spotify_id"])
            if r["image_url"]:
                conn.execute(update(db.artists).where(db.artists.c.id == artist_map[r["id"]], db.artists.c.image_url.is_(None))
                             .values(image_url=r["image_url"], image_url_small=r["image_url_small"], enriched_at=db.now_ms()))
        track_map: dict[int, int] = {}
        for r in old.execute("SELECT * FROM tracks"):
            track_map[r["id"]] = catalog.track(
                r["spotify_id"], r["name"], artist_map[r["artist_id"]], album_name=r["album_name"],
                album_spotify_id=r["album_spotify_id"], duration_ms=r["duration_ms"],
            )
            if r["image_url"]:
                conn.execute(update(db.tracks).where(db.tracks.c.id == track_map[r["id"]], db.tracks.c.image_url.is_(None))
                             .values(image_url=r["image_url"], image_url_small=r["image_url_small"], enriched_at=db.now_ms()))
        writer = PlayWriter(conn, user_id)
        rows = old.execute(
            "SELECT * FROM plays WHERE user_id = ? ORDER BY CASE WHEN source = 'live' THEN 1 ELSE 0 END, played_at",
            (source_user["user_id"],),
        )
        for r in rows:
            track_id = track_map.get(r["track_id"])
            if track_id is None:
                continue
            if r["source"] == "live":
                writer.add_live(track_id, r["played_at"], r["ms_played"] or None)
            else:
                writer.add_archive(track_id, r["played_at"], dict(
                    ms_played=r["ms_played"], platform=r["platform"], country=r["country"], reason_start=r["reason_start"],
                    reason_end=r["reason_end"], shuffle=_b(r["shuffle"]), skipped=_b(r["skipped"]), offline=_b(r["offline"]),
                    incognito=_b(r["incognito"]),
                ))
        writer.flush()
        counts = writer.counts
    old.close()
    finish_run(run_id, "ok", received=counts.received, inserted=counts.inserted, merged=counts.merged,
               duplicates=counts.duplicates, message="Imported a Sonus database.")
    return {"plays": counts.inserted, "duplicates": counts.duplicates}


def _b(value):
    return None if value is None else bool(value)
