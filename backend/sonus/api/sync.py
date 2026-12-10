"""Live sync, archive imports and their status."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from sqlalchemy import desc, func, select

from .. import db
from ..config import settings
from ..deps import CurrentUser, current_user
from ..services import enrich, importer
from ..services.sync import sync_user
from ..spotify.client import SpotifyClient, pick_images

router = APIRouter(prefix="/api", tags=["sync"])


def _run(r) -> dict:
    return {
        "id": r.id, "kind": r.kind, "trigger": r.trigger, "status": r.status,
        "started_at": r.started_at, "finished_at": r.finished_at,
        "received": r.received, "inserted": r.inserted, "merged": r.merged, "duplicates": r.duplicates,
        "message": r.message, "gap": {"from": r.gap_from, "to": r.gap_to} if r.gap_from else None,
    }


@router.get("/sync/status")
def status(user: CurrentUser = Depends(current_user)):
    r, p = db.sync_runs, db.plays
    with db.connect() as conn:
        runs = conn.execute(select(r).where(r.c.user_id == user.id).order_by(desc(r.c.started_at)).limit(15)).all()
        last_ok = conn.execute(
            select(func.max(r.c.finished_at)).where(r.c.user_id == user.id, r.c.kind == "live", r.c.status == "ok")
        ).scalar()
        sources = dict(conn.execute(select(p.c.source, func.count()).where(p.c.user_id == user.id).group_by(p.c.source)).all())
        estimated = conn.execute(select(func.count()).where(p.c.user_id == user.id, p.c.ms_estimated.is_(True))).scalar()
        gaps = conn.execute(
            select(r.c.gap_from, r.c.gap_to).where(r.c.user_id == user.id, r.c.gap_from.is_not(None)).order_by(desc(r.c.gap_from)).limit(5)
        ).all()
        connected = conn.execute(select(db.spotify_tokens.c.user_id).where(db.spotify_tokens.c.user_id == user.id)).first() is not None
    interval = settings.sync_interval_minutes
    return {
        "connected": connected,
        "sync_enabled": user.sync_enabled,
        "interval_minutes": interval,
        "last_success_at": last_ok,
        "next_sync_at": (last_ok + interval * 60_000) if (last_ok and interval > 0 and user.sync_enabled) else None,
        "plays": {"archive": sources.get("archive", 0), "live": sources.get("live", 0), "estimated": estimated},
        "gaps": [{"from": g.gap_from, "to": g.gap_to} for g in gaps],
        "runs": [_run(x) for x in runs],
        "enrich_pending": enrich.pending_count(),
    }


@router.post("/sync/now")
def sync_now(user: CurrentUser = Depends(current_user)):
    return sync_user(user.id, trigger="manual")


@router.post("/imports")
async def upload(file: UploadFile, user: CurrentUser = Depends(current_user)):
    name = (file.filename or "upload").lower()
    if not name.endswith((".zip", ".json", ".db")):
        raise HTTPException(400, "Upload my_spotify_data.zip, a Streaming_History_Audio_*.json file, or a sonus.db.")
    limit = settings.max_upload_mb * 1024 * 1024
    tmp = tempfile.NamedTemporaryFile(prefix="sonus-import-", suffix=Path(name).suffix, delete=False)
    size = 0
    try:
        with tmp:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"That file is larger than {settings.max_upload_mb} MB.")
                tmp.write(chunk)
    except HTTPException:
        Path(tmp.name).unlink(missing_ok=True)
        raise
    run_id = importer.import_in_background(user.id, Path(tmp.name))
    return {"run_id": run_id}


@router.get("/imports/{run_id}")
def import_status(run_id: int, user: CurrentUser = Depends(current_user)):
    r = db.sync_runs
    with db.connect() as conn:
        row = conn.execute(select(r).where(r.c.id == run_id, r.c.user_id == user.id)).first()
    if row is None:
        raise HTTPException(404, "No such import.")
    return _run(row)


@router.get("/spotify/top/{kind}")
def spotify_top(
    kind: str,
    time_range: str = Query("medium_term", pattern="^(short_term|medium_term|long_term)$"),
    user: CurrentUser = Depends(current_user),
):
    """Spotify's own ranking, for comparison with yours."""
    if kind not in ("artists", "tracks"):
        raise HTTPException(400, "kind must be artists or tracks.")
    data = SpotifyClient(user.id).top(kind, time_range, 50)
    items = []
    for i in data.get("items", []):
        if kind == "artists":
            images = i.get("images")
            sub = None
        else:
            images = (i.get("album") or {}).get("images")
            sub = ", ".join(x.get("name", "") for x in i.get("artists") or [])
        large, small = pick_images(images)
        items.append({"id": i.get("id"), "name": i.get("name"), "sub": sub, "image": small or large, "url": (i.get("external_urls") or {}).get("spotify")})
    return items
