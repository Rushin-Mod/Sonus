"""Daily backups of the SQLite database, kept in DATA_DIR/backups.

Uses SQLite's online backup, so it is safe while Sonus is running. Postgres
users back up with their database host's tools instead.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from ..config import settings

log = logging.getLogger("sonus.backup")


def _db_path() -> Path | None:
    url = settings.database_url
    if not url.startswith("sqlite:///"):
        return None
    path = Path(url.split("///", 1)[1])
    return path if path.exists() else None


def backup_dir() -> Path:
    return settings.data_dir / "backups"


def daily_backup() -> Path | None:
    """Make today's backup if it doesn't exist yet and prune old ones."""
    if settings.backup_keep_days <= 0:
        return None
    source = _db_path()
    if source is None:
        return None
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"sonus-{date.today().isoformat()}.db"
    if not target.exists():
        tmp = target.with_suffix(".db.part")
        src = sqlite3.connect(source)
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        tmp.replace(target)
        log.info("Backed up the database to %s", target)
    cutoff = date.today() - timedelta(days=settings.backup_keep_days)
    for old in folder.glob("sonus-*.db"):
        try:
            if date.fromisoformat(old.stem.removeprefix("sonus-")) < cutoff:
                old.unlink()
        except ValueError:
            continue
    return target
