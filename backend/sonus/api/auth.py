"""Sign in with Spotify (authorization code + PKCE), sessions, sign out."""

from __future__ import annotations

import logging
import threading

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import delete, func, insert, select, update

from .. import db
from ..config import settings
from ..deps import SESSION_COOKIE, CurrentUser, current_user
from ..security import hash_token, new_pkce_pair, new_session_token, new_state
from ..spotify import client as spotify
from ..spotify.client import SpotifyError, pick_images

log = logging.getLogger("sonus.auth")
router = APIRouter(prefix="/api/auth", tags=["auth"])

STATE_TTL_MS = 10 * 60_000


def _error_redirect(message: str) -> RedirectResponse:
    from urllib.parse import quote

    return RedirectResponse(f"/?auth_error={quote(message)}", status_code=303)


@router.get("/login")
def login():
    if not settings.spotify_configured:
        raise HTTPException(503, "Spotify isn't set up yet. Add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET to .env.")
    state = new_state()
    verifier, challenge = new_pkce_pair()
    with db.connect() as conn:
        conn.execute(delete(db.oauth_states).where(db.oauth_states.c.created_at < db.now_ms() - STATE_TTL_MS))
        conn.execute(insert(db.oauth_states).values(state=state, code_verifier=verifier, created_at=db.now_ms()))
    return RedirectResponse(spotify.authorize_url(state, challenge), status_code=303)


@router.get("/callback")
def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    if not state:
        return _error_redirect("Spotify sign-in was missing its security check. Try again.")
    with db.connect() as conn:
        row = conn.execute(select(db.oauth_states).where(db.oauth_states.c.state == state)).first()
        conn.execute(delete(db.oauth_states).where(db.oauth_states.c.state == state))
    if row is None or db.now_ms() - row.created_at > STATE_TTL_MS:
        return _error_redirect("That sign-in link expired. Try again.")
    if error:
        return _error_redirect("Spotify sign-in was cancelled." if error == "access_denied" else f"Spotify sign-in failed: {error}")
    if not code:
        return _error_redirect("Spotify didn't send a sign-in code. Try again.")

    try:
        tokens = spotify.exchange_code(code, row.code_verifier)
        profile = spotify.get_profile_with_token(tokens["access_token"])
    except SpotifyError as exc:
        return _error_redirect(str(exc))

    spotify_id = profile.get("id")
    if not spotify_id:
        return _error_redirect("Spotify didn't return your account id.")
    if settings.allowed_spotify_ids and spotify_id not in settings.allowed_spotify_ids:
        return _error_redirect("This Sonus server is invite-only, and your Spotify account isn't on its list.")

    avatar, _ = pick_images(profile.get("images"))
    u = db.users
    with db.connect() as conn:
        user = conn.execute(select(u.c.id).where(u.c.spotify_id == spotify_id)).first()
        if user is None:
            # History migrated from Sonus 1 has no owner yet. The first account to
            # sign in on this server claims it (there are no other accounts yet).
            unclaimed = conn.execute(select(u.c.id).where(u.c.spotify_id.is_(None)).order_by(u.c.id).limit(1)).first()
            claimed_count = conn.execute(select(func.count()).select_from(u).where(u.c.spotify_id.is_not(None))).scalar()
            if unclaimed is not None and claimed_count == 0:
                user_id = unclaimed.id
                conn.execute(update(u).where(u.c.id == user_id).values(spotify_id=spotify_id))
                log.info("Spotify account %s claimed the migrated history", spotify_id)
            else:
                user_id = conn.execute(insert(u).values(spotify_id=spotify_id, created_at=db.now_ms())).inserted_primary_key[0]
        else:
            user_id = user.id
        conn.execute(
            update(u)
            .where(u.c.id == user_id)
            .values(display_name=profile.get("display_name") or spotify_id, avatar_url=avatar, last_login_at=db.now_ms())
        )
        spotify.save_tokens(conn, user_id, tokens)

        token = new_session_token()
        conn.execute(
            insert(db.sessions).values(
                id=hash_token(token),
                user_id=user_id,
                created_at=db.now_ms(),
                expires_at=db.now_ms() + settings.session_days * 86_400_000,
                user_agent=(request.headers.get("user-agent") or "")[:256],
            )
        )

    # First sync right away so the dashboard isn't empty.
    threading.Thread(target=lambda: _safe_sync(user_id), daemon=True).start()

    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86_400,
        httponly=True,
        samesite="lax",
        secure=settings.secure_cookies,
        path="/",
    )
    return response


def _safe_sync(user_id: int) -> None:
    from ..services.sync import sync_user

    try:
        sync_user(user_id, trigger="login")
    except Exception as exc:
        log.warning("First sync after sign-in failed: %s", exc)


@router.post("/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with db.connect() as conn:
            conn.execute(delete(db.sessions).where(db.sessions.c.id == hash_token(token)))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/logout-everywhere")
def logout_everywhere(response: Response, user: CurrentUser = Depends(current_user)):
    with db.connect() as conn:
        conn.execute(delete(db.sessions).where(db.sessions.c.user_id == user.id))
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}
