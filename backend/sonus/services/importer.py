"""Import Spotify's "Extended streaming history" export.

Accepts the my_spotify_data.zip Spotify emails you, or the individual
Streaming_History_Audio_*.json files. Podcasts, audiobooks and videos are
skipped. Plays that live sync already saved are upgraded with the exact
archive data instead of duplicated (see services/plays.py).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import zipfile
from pathlib import Path
from typing import Iterator

from . import sync as sync_service
from .. import db
from .catalog import Catalog
from .plays import PlayWriter, is_skip, parse_ts

log = logging.getLogger("sonus.import")


class ImportError_(ValueError):
    pass


def _audio_name(name: str) -> bool:
    base = Path(name).name
    return base.startswith("Streaming_History_Audio_") and base.lower().endswith(".json")


def iter_archive_files(path: Path) -> Iterator[tuple[str, list]]:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = sorted(n for n in archive.namelist() if _audio_name(n))
            if not names:
                basic = [n for n in archive.namelist() if Path(n).name.startswith("StreamingHistory")]
                if basic:
                    raise ImportError_(
                        "This is Spotify's basic \"Account data\" export, which has no track ids. "
                        "Request \"Extended streaming history\" on Spotify's privacy page instead."
                    )
                raise ImportError_("No Streaming_History_Audio_*.json files found in this zip.")
            for name in names:
                with archive.open(name) as fh:
                    yield Path(name).name, json.load(fh)
    else:
        with open(path, "rb") as fh:
            try:
                data = json.load(fh)
            except ValueError as exc:
                raise ImportError_("That file is neither a zip nor a JSON streaming history file.") from exc
        if not isinstance(data, list):
            raise ImportError_("Unexpected JSON: expected a list of plays.")
        yield path.name, data


def is_sqlite(path: Path) -> bool:
    with open(path, "rb") as fh:
        return fh.read(16) == b"SQLite format 3\x00"


def import_file(user_id: int, path: Path, run_id: int | None = None) -> dict:
    run_id = run_id or sync_service.start_run(user_id, "import", "upload")
    if is_sqlite(path):
        # A sonus.db backup or another Sonus database: merge its history into this account.
        from . import dbimport

        if dbimport.is_current_db(path):
            result = dbimport.merge_current(path, user_id, run_id)
            return {"inserted": result["plays"], "duplicates": result["duplicates"]}
        if not dbimport.is_classic_db(path):
            sync_service.finish_run(run_id, "error", message="That database isn't a Sonus database.")
            raise ImportError_("That database isn't a Sonus database.")
        result = dbimport.import_classic(path, echo=lambda _m: None, user_id=user_id, run_id=run_id)
        return {"inserted": result["plays"], "duplicates": result["duplicates"]}
    totals = {"received": 0, "inserted": 0, "merged": 0, "duplicates": 0, "not_music": 0, "files": 0}
    try:
        with db.connect() as conn:
            catalog = Catalog(conn)
            writer = PlayWriter(conn, user_id)
            for filename, records in iter_archive_files(path):
                totals["files"] += 1
                for record in records:
                    if not isinstance(record, dict):
                        continue
                    uri = record.get("spotify_track_uri")
                    name = record.get("master_metadata_track_name")
                    if not uri or not name or not record.get("ts"):
                        totals["not_music"] += 1
                        continue
                    artist_id = catalog.artist(record.get("master_metadata_album_artist_name") or "Unknown artist")
                    track_id = catalog.track(
                        uri.rsplit(":", 1)[-1], name, artist_id, album_name=record.get("master_metadata_album_album_name")
                    )
                    ms_played = int(record.get("ms_played") or 0)
                    writer.add_archive(
                        track_id,
                        parse_ts(record["ts"]),
                        dict(
                            ms_played=ms_played,
                            platform=(record.get("platform") or None),
                            country=record.get("conn_country") or record.get("country"),
                            reason_start=record.get("reason_start"),
                            reason_end=record.get("reason_end"),
                            shuffle=_b(record.get("shuffle")),
                            skipped=is_skip(record.get("skipped"), record.get("reason_end"), ms_played),
                            offline=_b(record.get("offline")),
                            incognito=_b(record.get("incognito_mode")),
                        ),
                    )
                writer.flush()
                log.info("Imported %s for user %s", filename, user_id)
            c = writer.counts
            totals.update(received=c.received, inserted=c.inserted, merged=c.merged, duplicates=c.duplicates)
        sync_service.finish_run(
            run_id,
            "ok",
            received=totals["received"],
            inserted=totals["inserted"],
            merged=totals["merged"],
            duplicates=totals["duplicates"],
            message=f"{totals['files']} file(s); {totals['not_music']:,} podcast or video entries skipped.",
        )
        return totals
    except ImportError_ as exc:
        sync_service.finish_run(run_id, "error", message=str(exc))
        raise
    except Exception as exc:
        log.exception("Import failed")
        sync_service.finish_run(run_id, "error", message=f"Import failed: {exc}")
        raise


def import_in_background(user_id: int, path: Path, delete_after: bool = True) -> int:
    run_id = sync_service.start_run(user_id, "import", "upload")

    def work():
        try:
            import_file(user_id, path, run_id)
        except Exception:
            pass
        finally:
            if delete_after:
                try:
                    os.unlink(path)
                except OSError:
                    pass

    threading.Thread(target=work, name=f"sonus-import-{run_id}", daemon=True).start()
    return run_id


def _b(value) -> bool | None:
    return None if value is None else bool(value)
