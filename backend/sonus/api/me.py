"""The signed-in account: profile, settings, export, delete."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import delete, select, update

from .. import db
from ..deps import SESSION_COOKIE, CurrentUser, current_user
from ..services.stats import get_tz

router = APIRouter(prefix="/api/me", tags=["account"])


@router.get("")
def me(user: CurrentUser = Depends(current_user)):
    with db.connect() as conn:
        has_tokens = conn.execute(select(db.spotify_tokens.c.user_id).where(db.spotify_tokens.c.user_id == user.id)).first() is not None
    return {
        "id": user.id,
        "spotify_id": user.spotify_id,
        "display_name": user.display_name,
        "avatar_url": user.avatar_url,
        "timezone": user.timezone,
        "sync_enabled": user.sync_enabled,
        "spotify_connected": has_tokens,
        "profile_url": f"https://open.spotify.com/user/{user.spotify_id}" if user.spotify_id else None,
    }


class Settings(BaseModel):
    timezone: str | None = None
    sync_enabled: bool | None = None


@router.patch("")
def update_settings(body: Settings, user: CurrentUser = Depends(current_user)):
    values = {}
    if body.timezone is not None:
        if get_tz(body.timezone).key != body.timezone:
            raise HTTPException(400, "Unknown time zone.")
        values["timezone"] = body.timezone
    if body.sync_enabled is not None:
        values["sync_enabled"] = body.sync_enabled
    if values:
        with db.connect() as conn:
            conn.execute(update(db.users).where(db.users.c.id == user.id).values(**values))
    return {"ok": True, **values}


@router.get("/export.csv")
def export_csv(user: CurrentUser = Depends(current_user)):
    p, t, a = db.plays, db.tracks, db.artists

    def rows():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["played_at_utc", "track", "artist", "album", "ms_played", "ms_estimated", "skipped", "platform", "source", "spotify_track_id"])
        yield buffer.getvalue()
        with db.connect() as conn:
            result = conn.execution_options(yield_per=2000).execute(
                select(p.c.played_at, t.c.name, a.c.name.label("artist"), t.c.album_name, p.c.ms_played, p.c.ms_estimated,
                       p.c.skipped, p.c.platform, p.c.source, t.c.spotify_id)
                .select_from(p.join(t, t.c.id == p.c.track_id).join(a, a.c.id == t.c.artist_id))
                .where(p.c.user_id == user.id)
                .order_by(p.c.played_at)
            )
            for r in result:
                buffer.seek(0)
                buffer.truncate()
                writer.writerow([
                    datetime.fromtimestamp(r.played_at / 1000, timezone.utc).isoformat().replace("+00:00", "Z"),
                    r.name, r.artist, r.album_name, r.ms_played, int(bool(r.ms_estimated)),
                    "" if r.skipped is None else int(r.skipped), r.platform or "", r.source, r.spotify_id,
                ])
                yield buffer.getvalue()

    return StreamingResponse(rows(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="sonus-history.csv"'})


@router.delete("")
def delete_account(response: Response, user: CurrentUser = Depends(current_user)):
    """Delete this account and every play, token and session that belongs to it."""
    with db.connect() as conn:
        for table in (db.plays, db.sync_runs, db.sessions, db.spotify_tokens):
            conn.execute(delete(table).where(table.c.user_id == user.id))
        conn.execute(delete(db.users).where(db.users.c.id == user.id))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}
