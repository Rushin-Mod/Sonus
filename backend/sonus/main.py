"""The Sonus web app: JSON API under /api, the built frontend everywhere else."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, db
from .api import auth, me, stats, sync
from .config import PROJECT_ROOT, settings
from .services.sync import start_scheduler, stop_scheduler
from .spotify.client import SpotifyError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("sonus")

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not settings.secret_key:
        raise RuntimeError(
            "SECRET_KEY is not set. On your PC run `python run.py`, which creates it. "
            "On a server, set it as a secret (e.g. `fly secrets set SECRET_KEY=...`)."
        )
    db.init_db()
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="Sonus", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"]
    )


@app.middleware("http")
async def guard(request: Request, call_next):
    # Spotify only accepts 127.0.0.1 as a loopback redirect, and cookies set on
    # 127.0.0.1 are not sent to "localhost". Keep everyone on one host name.
    host = request.headers.get("host", "")
    if not settings.public_url and host.split(":")[0] == "localhost":
        return RedirectResponse(str(request.url.replace(hostname="127.0.0.1")), status_code=307)

    # CSRF: the session cookie is SameSite=Lax, and every state-changing API
    # call must carry a custom header, which other sites cannot send without
    # a CORS preflight that Sonus does not allow.
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-sonus") != "1":
            return JSONResponse({"detail": "Missing X-Sonus header."}, status_code=403)
    return await call_next(request)


@app.exception_handler(SpotifyError)
async def spotify_error(_request: Request, exc: SpotifyError):
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
    return JSONResponse({"detail": str(exc)}, status_code=exc.status, headers=headers)


@app.exception_handler(ValueError)
async def value_error(_request: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


for module in (auth, me, stats, sync):
    app.include_router(module.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": __version__, "spotify_configured": settings.spotify_configured}


@app.get("/api/setup")
def setup():
    return {
        "spotify_configured": settings.spotify_configured,
        "redirect_uri": settings.redirect_uri,
        "sync_interval_minutes": settings.sync_interval_minutes,
        "version": __version__,
    }


# --- Frontend ---------------------------------------------------------------

if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith("api/"):
        return JSONResponse({"detail": "Not found."}, status_code=404)
    candidate = (FRONTEND_DIST / path).resolve()
    if path and candidate.is_file() and FRONTEND_DIST.resolve() in candidate.parents:
        return FileResponse(candidate)
    index = FRONTEND_DIST / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse(
        {"detail": "The frontend isn't built. Run `npm install && npm run build` in frontend/, or use the release zip."},
        status_code=503,
    )
