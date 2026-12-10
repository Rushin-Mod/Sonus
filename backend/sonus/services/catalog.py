"""Shared artist and track catalog.

The catalog is shared by all users: a track is the same track whoever
plays it. Only plays belong to a user.
"""

from __future__ import annotations

from sqlalchemy import Connection, insert, select, update

from .. import db
from ..spotify.client import pick_images


class Catalog:
    """Caches ids in memory for the length of one sync or import."""

    def __init__(self, conn: Connection):
        self.conn = conn
        self._artists_by_name: dict[str, int] = {}
        self._artists_by_sid: dict[str, int] = {}
        self._tracks: dict[str, int] = {}

    def artist(self, name: str, spotify_id: str | None = None, images: list | None = None) -> int:
        name = (name or "Unknown artist").strip()[:512]
        if spotify_id and spotify_id in self._artists_by_sid:
            return self._artists_by_sid[spotify_id]
        if not spotify_id and name in self._artists_by_name:
            return self._artists_by_name[name]

        a = db.artists
        row = None
        if spotify_id:
            row = self.conn.execute(select(a.c.id).where(a.c.spotify_id == spotify_id)).first()
            if row is None:
                # An archive-imported artist with this name and no id yet: adopt it.
                row = self.conn.execute(
                    select(a.c.id).where(a.c.name == name, a.c.spotify_id.is_(None)).order_by(a.c.id).limit(1)
                ).first()
                if row is not None:
                    self.conn.execute(update(a).where(a.c.id == row.id).values(spotify_id=spotify_id))
        else:
            row = self.conn.execute(select(a.c.id).where(a.c.name == name).order_by(a.c.id).limit(1)).first()

        if row is None:
            large, small = pick_images(images)
            artist_id = self.conn.execute(
                insert(a).values(name=name, spotify_id=spotify_id, image_url=large, image_url_small=small)
            ).inserted_primary_key[0]
        else:
            artist_id = row.id

        if spotify_id:
            self._artists_by_sid[spotify_id] = artist_id
        else:
            self._artists_by_name[name] = artist_id
        return artist_id

    def track(
        self,
        spotify_id: str,
        name: str,
        artist_id: int,
        album_name: str | None = None,
        album_spotify_id: str | None = None,
        duration_ms: int | None = None,
        images: list | None = None,
    ) -> int:
        if spotify_id in self._tracks:
            return self._tracks[spotify_id]
        t = db.tracks
        row = self.conn.execute(select(t.c.id, t.c.duration_ms, t.c.image_url).where(t.c.spotify_id == spotify_id)).first()
        large, small = pick_images(images)
        if row is None:
            track_id = self.conn.execute(
                insert(t).values(
                    spotify_id=spotify_id,
                    name=(name or "Unknown track")[:512],
                    artist_id=artist_id,
                    album_name=album_name,
                    album_spotify_id=album_spotify_id,
                    duration_ms=duration_ms,
                    image_url=large,
                    image_url_small=small,
                    enriched_at=db.now_ms() if large else None,
                )
            ).inserted_primary_key[0]
        else:
            track_id = row.id
            # Live data is richer than archive data; fill what is missing.
            changes = {}
            if duration_ms and not row.duration_ms:
                changes["duration_ms"] = duration_ms
            if large and not row.image_url:
                changes.update(image_url=large, image_url_small=small, enriched_at=db.now_ms())
            if album_spotify_id:
                changes["album_spotify_id"] = album_spotify_id
            if changes:
                self.conn.execute(update(t).where(t.c.id == track_id).values(**changes))
        self._tracks[spotify_id] = track_id
        return track_id

    def track_from_api(self, track: dict) -> int | None:
        """Catalog a track object from the Web API. None for local files."""
        sid = track.get("id")
        artists = track.get("artists") or []
        if not sid or not artists:
            return None
        album = track.get("album") or {}
        lead = artists[0]
        artist_id = self.artist(lead.get("name"), lead.get("id"))
        return self.track(
            sid,
            track.get("name"),
            artist_id,
            album_name=album.get("name"),
            album_spotify_id=album.get("id"),
            duration_ms=track.get("duration_ms"),
            images=album.get("images"),
        )
