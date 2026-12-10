"""Settings, read once from the environment and the project's .env file."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(PROJECT_ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    return int(value) if value else default


def _list(name: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, "").split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    host: str = os.getenv("HOST", "127.0.0.1")
    port: int = _int("PORT", 8000)

    # Where the browser reaches Sonus. Spotify only accepts 127.0.0.1 (not
    # "localhost") for loopback redirect URIs, so that is the default.
    public_url: str = os.getenv("PUBLIC_URL", "").rstrip("/")

    # Where the SQLite database lives. On a server, point this at the persistent disk (e.g. /data).
    data_dir: Path = Path(os.getenv("DATA_DIR", "") or PROJECT_ROOT / "data")

    database_url: str = os.getenv("DATABASE_URL", "")

    secret_key: str = os.getenv("SECRET_KEY", "")

    spotify_client_id: str = os.getenv("SPOTIFY_CLIENT_ID", "")
    spotify_client_secret: str = os.getenv("SPOTIFY_CLIENT_SECRET", "")
    spotify_redirect_uri: str = os.getenv("SPOTIFY_REDIRECT_URI", "")

    # PKCE on top of the client secret. Set to false if sign-in ever fails with "invalid_request".
    use_pkce: bool = _bool("SPOTIFY_USE_PKCE", True)

    # Spotify only remembers your last 50 plays, so sync well before that fills.
    sync_interval_minutes: int = _int("SYNC_INTERVAL_MINUTES", 20)

    session_days: int = _int("SESSION_DAYS", 30)

    # Daily SQLite backups into DATA_DIR/backups; how many days to keep (0 turns them off).
    backup_keep_days: int = _int("BACKUP_KEEP_DAYS", 14)

    # Optional: only these Spotify user ids may sign in (comma separated).
    allowed_spotify_ids: list[str] = field(default_factory=lambda: _list("ALLOWED_SPOTIFY_IDS"))

    # Extra origins allowed to call the API (only needed for a separately hosted frontend).
    cors_origins: list[str] = field(default_factory=lambda: _list("CORS_ORIGINS"))

    max_upload_mb: int = _int("MAX_UPLOAD_MB", 500)

    def __post_init__(self):
        if not self.database_url:
            object.__setattr__(self, "database_url", f"sqlite:///{(self.data_dir / 'sonus.db').as_posix()}")

    @property
    def is_hosted(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def base_url(self) -> str:
        return self.public_url or f"http://{self.host if self.host not in ('0.0.0.0', '::') else '127.0.0.1'}:{self.port}"

    @property
    def redirect_uri(self) -> str:
        return self.spotify_redirect_uri or f"{self.base_url}/api/auth/callback"

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def spotify_configured(self) -> bool:
        return bool(self.spotify_client_id and self.spotify_client_secret)


settings = Settings()
