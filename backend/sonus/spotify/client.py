"""Spotify Web API client for one user.

Lessons carried over from the Sonus 1 sync fix:
- one shared client with a refresh lock, so parallel requests and the
  background sync never refresh the same token twice;
- 401: refresh once and retry; revoked logins become a clear SpotifyAuthError;
- 429: honour Retry-After (short waits only, then give up with the wait time);
- 5xx and network errors: retry with exponential backoff;
- 403 in Development Mode means the account is not on the app's allowlist.
"""

from __future__ import annotations

import base64
import logging
import random
import threading
import time
from collections import defaultdict
from urllib.parse import urlencode

import httpx
from sqlalchemy import select, update

from .. import db
from ..config import settings
from ..security import decrypt, encrypt

log = logging.getLogger("sonus.spotify")

API = "https://api.spotify.com/v1"
AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"

# user-read-email is no longer useful (Spotify removed email from /me in
# February 2026), so Sonus asks only for what it uses.
SCOPES = ["user-read-private", "user-read-recently-played", "user-top-read"]

MAX_ATTEMPTS = 4
MAX_RETRY_AFTER = 30
TIMEOUT = httpx.Timeout(15.0, connect=10.0)

_http = httpx.Client(timeout=TIMEOUT, headers={"User-Agent": "Sonus/2"})
_refresh_locks: defaultdict[int, threading.Lock] = defaultdict(threading.Lock)


class SpotifyError(Exception):
    """A Spotify call failed. status is the HTTP status Sonus should answer with."""

    def __init__(self, message: str, status: int = 502, retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


class SpotifyAuthError(SpotifyError):
    """The user must sign in with Spotify again."""

    def __init__(self, message: str = "Your Spotify sign-in has expired. Sign in again."):
        super().__init__(message, status=401)


# --- OAuth -----------------------------------------------------------------

def authorize_url(state: str, code_challenge: str) -> str:
    params: dict = {
        "client_id": settings.spotify_client_id,
        "response_type": "code",
        "redirect_uri": settings.redirect_uri,
        "scope": " ".join(SCOPES),
        "state": state,
    }
    if settings.use_pkce:
        params.update(code_challenge_method="S256", code_challenge=code_challenge)
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


def _basic_auth() -> str:
    raw = f"{settings.spotify_client_id}:{settings.spotify_client_secret}".encode()
    return "Basic " + base64.b64encode(raw).decode()


def _token_request(data: dict) -> dict:
    try:
        response = _http.post(TOKEN_URL, data=data, headers={"Authorization": _basic_auth()})
    except httpx.HTTPError as exc:
        raise SpotifyError(f"Could not reach Spotify: {exc}", status=503) from exc
    if response.status_code == 400:
        body = _json(response)
        if body.get("error") == "invalid_grant":
            raise SpotifyAuthError()
        raise SpotifyError(f"Spotify sign-in failed: {body.get('error_description') or body.get('error')}", 400)
    if response.status_code >= 400:
        raise SpotifyError(f"Spotify sign-in failed ({response.status_code}).", 502)
    return response.json()


def exchange_code(code: str, code_verifier: str) -> dict:
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": settings.redirect_uri}
    if settings.use_pkce:
        data["code_verifier"] = code_verifier
    return _token_request(data)


def get_profile_with_token(access_token: str) -> dict:
    response = _http.get(f"{API}/me", headers={"Authorization": f"Bearer {access_token}"})
    if response.status_code == 403:
        raise SpotifyError(
            "Spotify refused access (403). While the app is in Development Mode, only accounts "
            "added under User Management in the Spotify developer dashboard can sign in.",
            403,
        )
    if response.status_code >= 400:
        raise SpotifyError(f"Spotify returned {response.status_code} for your profile.")
    return response.json()


def save_tokens(conn, user_id: int, tokens: dict, previous_refresh: str | None = None) -> str:
    access = tokens["access_token"]
    refresh = tokens.get("refresh_token") or previous_refresh
    if not refresh:
        raise SpotifyError("Spotify did not return a refresh token.")
    values = dict(
        access_token=encrypt(access),
        refresh_token=encrypt(refresh),
        expires_at=db.now_ms() + int(tokens.get("expires_in", 3600)) * 1000,
        scope=tokens.get("scope"),
        updated_at=db.now_ms(),
    )
    exists = conn.execute(select(db.spotify_tokens.c.user_id).where(db.spotify_tokens.c.user_id == user_id)).first()
    if exists:
        conn.execute(update(db.spotify_tokens).where(db.spotify_tokens.c.user_id == user_id).values(**values))
    else:
        conn.execute(db.spotify_tokens.insert().values(user_id=user_id, **values))
    return access


# --- Per-user client ---------------------------------------------------------

def _json(response: httpx.Response) -> dict:
    try:
        data = response.json()
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


class SpotifyClient:
    def __init__(self, user_id: int):
        self.user_id = user_id

    # tokens
    def _load(self):
        with db.connect() as conn:
            return conn.execute(select(db.spotify_tokens).where(db.spotify_tokens.c.user_id == self.user_id)).first()

    def _access_token(self, force_refresh: bool = False, rejected: str | None = None) -> str:
        row = self._load()
        if row is None:
            raise SpotifyAuthError("Sign in with Spotify to sync your listening.")
        access = decrypt(row.access_token)
        if access and not force_refresh and row.expires_at - db.now_ms() > 60_000:
            return access
        with _refresh_locks[self.user_id]:
            row = self._load()
            if row is None:
                raise SpotifyAuthError()
            access = decrypt(row.access_token)
            # Another thread may have refreshed while we waited for the lock.
            if access and access != rejected and row.expires_at - db.now_ms() > 60_000:
                return access
            refresh = decrypt(row.refresh_token)
            if not refresh:
                raise SpotifyAuthError("Sonus can't read your saved Spotify sign-in (the secret key changed). Sign in again.")
            tokens = _token_request({"grant_type": "refresh_token", "refresh_token": refresh})
            with db.connect() as conn:
                access = save_tokens(conn, self.user_id, tokens, previous_refresh=refresh)
            log.info("Refreshed Spotify token for user %s", self.user_id)
            return access

    # requests
    def get(self, path: str, params: dict | None = None) -> dict:
        url = path if path.startswith("http") else f"{API}{path}"
        token = self._access_token()
        refreshed = False
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = _http.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
            except httpx.HTTPError as exc:
                if attempt == MAX_ATTEMPTS:
                    raise SpotifyError(f"Could not reach Spotify: {exc}", 503) from exc
                time.sleep(_backoff(attempt))
                continue

            status = response.status_code
            if status == 401:
                if refreshed:
                    raise SpotifyAuthError()
                refreshed = True
                token = self._access_token(force_refresh=True, rejected=token)
                continue
            if status == 403:
                raise SpotifyError(
                    "Spotify refused the request (403). In Development Mode this usually means "
                    "this account isn't on the app's allowlist, or a permission is missing.",
                    403,
                )
            if status == 429:
                retry_after = _retry_after(response)
                if retry_after > MAX_RETRY_AFTER or attempt == MAX_ATTEMPTS:
                    raise SpotifyError(
                        f"Spotify's rate limit was reached. Try again in {retry_after} seconds.",
                        429,
                        retry_after=retry_after,
                    )
                log.warning("Spotify 429 on %s; waiting %ss", path, retry_after)
                time.sleep(retry_after)
                continue
            if status >= 500:
                if attempt == MAX_ATTEMPTS:
                    raise SpotifyError(f"Spotify had a server error ({status}). Try again shortly.", 502)
                time.sleep(_backoff(attempt))
                continue
            if status == 404:
                raise SpotifyError("Not found on Spotify.", 404)
            if status >= 400:
                message = (_json(response).get("error") or {}).get("message", "")
                raise SpotifyError(f"Spotify returned {status}{': ' + message if message else ''}.", 502)
            return response.json()
        raise SpotifyError("Spotify request failed after several retries.", 502)

    def me(self) -> dict:
        return self.get("/me")

    def recently_played(self, limit: int = 50) -> dict:
        return self.get("/me/player/recently-played", {"limit": limit})

    def track(self, spotify_id: str) -> dict:
        # GET /tracks (several ids at once) was removed in February 2026; one at a time still works.
        return self.get(f"/tracks/{spotify_id}")

    def artist(self, spotify_id: str) -> dict:
        return self.get(f"/artists/{spotify_id}")

    def top(self, kind: str, time_range: str, limit: int = 50) -> dict:
        return self.get(f"/me/top/{kind}", {"time_range": time_range, "limit": limit})


def _retry_after(response: httpx.Response) -> int:
    try:
        return max(1, int(response.headers.get("Retry-After", "1")))
    except ValueError:
        return 5


def _backoff(attempt: int) -> float:
    return 2 ** (attempt - 1) + random.uniform(0, 0.5)


def pick_images(images: list[dict] | None) -> tuple[str | None, str | None]:
    """(large, small) image URLs from a Spotify images list."""
    images = sorted(images or [], key=lambda i: i.get("width") or 0, reverse=True)
    if not images:
        return None, None
    large = images[0].get("url")
    small = next((i.get("url") for i in reversed(images) if (i.get("width") or 0) >= 160), large)
    return large, small
