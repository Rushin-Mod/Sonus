"""Database engine and schema.

The schema is plain SQLAlchemy Core, so the same code runs on SQLite (the
default, one file in data/) and on Postgres (set DATABASE_URL) when several
people use one Sonus server.

Timestamps of plays are stored as integer milliseconds since the Unix epoch
(UTC). That makes de-duplication a simple numeric window, works the same on
every database, and sorts correctly whatever precision Spotify sent.
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Connection,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    event,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine

from .config import settings

SCHEMA_VERSION = 1

metadata = MetaData()


def now_ms() -> int:
    return int(time.time() * 1000)


# --- People and sign-in -------------------------------------------------

users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True),
    # Null only for history migrated from Sonus 1 whose owner is not known yet;
    # the first sign-in claims it.
    Column("spotify_id", String(128), unique=True, nullable=True),
    Column("display_name", String(256)),
    Column("avatar_url", Text),
    Column("timezone", String(64), nullable=False, default="UTC"),
    Column("sync_enabled", Boolean, nullable=False, default=True),
    Column("created_at", BigInteger, nullable=False, default=now_ms),
    Column("last_login_at", BigInteger),
)

spotify_tokens = Table(
    "spotify_tokens",
    metadata,
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    # Both tokens are encrypted with a key derived from SECRET_KEY.
    Column("access_token", Text, nullable=False),
    Column("refresh_token", Text, nullable=False),
    Column("expires_at", BigInteger, nullable=False),  # epoch ms
    Column("scope", Text),
    Column("updated_at", BigInteger, nullable=False, default=now_ms),
)

sessions = Table(
    "sessions",
    metadata,
    # SHA-256 of the cookie value; the raw value is never stored.
    Column("id", String(64), primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("created_at", BigInteger, nullable=False, default=now_ms),
    Column("expires_at", BigInteger, nullable=False),
    Column("user_agent", String(256)),
)

oauth_states = Table(
    "oauth_states",
    metadata,
    Column("state", String(128), primary_key=True),
    Column("code_verifier", String(128), nullable=False),
    Column("created_at", BigInteger, nullable=False, default=now_ms),
)

# --- Shared music catalog -----------------------------------------------

artists = Table(
    "artists",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("name", String(512), nullable=False, index=True),
    # Archive plays carry no artist id; it is filled in from the live API.
    Column("spotify_id", String(64), unique=True),
    Column("image_url", Text),
    Column("image_url_small", Text),
    Column("enriched_at", BigInteger),
)

tracks = Table(
    "tracks",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("spotify_id", String(64), nullable=False, unique=True),
    Column("name", String(512), nullable=False),
    Column("artist_id", Integer, ForeignKey("artists.id"), nullable=False, index=True),
    Column("album_name", String(512)),
    Column("album_spotify_id", String(64)),
    Column("duration_ms", Integer),
    Column("image_url", Text),
    Column("image_url_small", Text),
    Column("enriched_at", BigInteger),
)

# --- Listening history --------------------------------------------------

plays = Table(
    "plays",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("track_id", Integer, ForeignKey("tracks.id"), nullable=False),
    Column("played_at", BigInteger, nullable=False),  # epoch ms, UTC (when the play ended)
    Column("ms_played", Integer, nullable=False, default=0),
    # True when ms_played is the track length (live sync) rather than the
    # exact time from an archive. An archive import replaces it.
    Column("ms_estimated", Boolean, nullable=False, default=False),
    Column("source", String(16), nullable=False),  # "archive" or "live"
    Column("platform", String(128)),
    Column("country", String(8)),
    Column("reason_start", String(32)),
    Column("reason_end", String(32)),
    Column("shuffle", Boolean),
    Column("skipped", Boolean),  # null = unknown (live plays)
    Column("offline", Boolean),
    Column("incognito", Boolean),
    Index("ix_plays_user_time", "user_id", "played_at"),
    Index("ix_plays_user_track_time", "user_id", "track_id", "played_at"),
)

# --- Sync and import bookkeeping ----------------------------------------

sync_runs = Table(
    "sync_runs",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("kind", String(16), nullable=False),  # live | import | migrate
    Column("trigger", String(16)),  # manual | schedule | upload
    Column("status", String(16), nullable=False),  # running | ok | error
    Column("started_at", BigInteger, nullable=False, default=now_ms),
    Column("finished_at", BigInteger),
    Column("received", Integer, default=0),
    Column("inserted", Integer, default=0),
    Column("merged", Integer, default=0),
    Column("duplicates", Integer, default=0),
    Column("message", Text),
    Column("gap_from", BigInteger),
    Column("gap_to", BigInteger),
    Index("ix_sync_runs_user_started", "user_id", "started_at"),
)

app_meta = Table(
    "app_meta",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("value", Text, nullable=False),
)


# --- Engine ----------------------------------------------------------------

def _make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        path = url.split("///", 1)[-1]
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(eng, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):  # pragma: no cover - trivial
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            cursor.close()

        return eng
    return create_engine(url, pool_pre_ping=True)


engine = _make_engine(settings.database_url)


@contextmanager
def connect() -> Iterator[Connection]:
    """A connection in a transaction that commits on success."""
    with engine.begin() as conn:
        yield conn


def init_db() -> None:
    metadata.create_all(engine)
    with connect() as conn:
        row = conn.execute(select(app_meta.c.value).where(app_meta.c.key == "schema_version")).first()
        if row is None:
            conn.execute(insert(app_meta).values(key="schema_version", value=str(SCHEMA_VERSION)))
        elif int(row.value) != SCHEMA_VERSION:
            # Future schema changes are applied here, one version at a time.
            conn.execute(
                update(app_meta).where(app_meta.c.key == "schema_version").values(value=str(SCHEMA_VERSION))
            )


def get_meta(conn: Connection, key: str) -> str | None:
    row = conn.execute(select(app_meta.c.value).where(app_meta.c.key == key)).first()
    return row.value if row else None


def set_meta(conn: Connection, key: str, value: str) -> None:
    if get_meta(conn, key) is None:
        conn.execute(insert(app_meta).values(key=key, value=value))
    else:
        conn.execute(update(app_meta).where(app_meta.c.key == key).values(value=value))
