"""Request helpers: the signed-in user."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request
from sqlalchemy import select

from . import db
from .security import hash_token

SESSION_COOKIE = "sonus_session"


@dataclass
class CurrentUser:
    id: int
    spotify_id: str | None
    display_name: str | None
    avatar_url: str | None
    timezone: str
    sync_enabled: bool


def optional_user(request: Request) -> CurrentUser | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    s, u = db.sessions, db.users
    with db.connect() as conn:
        row = conn.execute(
            select(u.c.id, u.c.spotify_id, u.c.display_name, u.c.avatar_url, u.c.timezone, u.c.sync_enabled)
            .join(s, s.c.user_id == u.c.id)
            .where(s.c.id == hash_token(token), s.c.expires_at > db.now_ms())
        ).first()
    if row is None:
        return None
    return CurrentUser(row.id, row.spotify_id, row.display_name, row.avatar_url, row.timezone or "UTC", bool(row.sync_enabled))


def current_user(request: Request) -> CurrentUser:
    user = optional_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in with Spotify to continue.")
    return user
