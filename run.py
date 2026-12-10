#!/usr/bin/env python3
"""Start Sonus with one command:

    python run.py

The first run creates a private Python environment in .venv, installs
what Sonus needs, asks for your Spotify app's Client ID and secret, and
imports a sonus.db placed in this folder if it finds one. Every later run
just starts.

    python run.py --no-browser        start without opening a browser tab
    python run.py import PATH.db      import a sonus.db from another folder
    python run.py dev                 auto-reload the backend while you edit code
"""

from __future__ import annotations

import hashlib
import os
import secrets
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
REQUIREMENTS = ROOT / "requirements.txt"
ENV_FILE = ROOT / ".env"
IMPORT_DB = ROOT / "sonus.db"
WINDOWS = os.name == "nt"


def say(message: str = "") -> None:
    print(message, flush=True)


def fail(message: str) -> None:
    say()
    say(f"  ERROR: {message}")
    say()
    sys.exit(1)


# --- 1. Python and the virtual environment ---------------------------------

def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")


def in_venv() -> bool:
    return Path(sys.prefix).resolve() == VENV.resolve()


def ensure_venv_and_reexec() -> None:
    if sys.version_info < (3, 11):
        fail(f"Sonus needs Python 3.11 or newer; this is {sys.version.split()[0]}. Get it from https://www.python.org/downloads/")
    if in_venv():
        return
    python = venv_python()
    if not python.exists():
        say("- Creating a private Python environment in .venv (first run only)...")
        venv.EnvBuilder(with_pip=True, clear=VENV.exists()).create(VENV)
    stamp = VENV / ".requirements.sha256"
    wanted = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    if not stamp.exists() or stamp.read_text().strip() != wanted:
        say("- Installing Sonus's Python packages (about a minute the first time)...")
        cmd = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", str(REQUIREMENTS)]
        if subprocess.call(cmd) != 0:
            fail("Installing packages failed. Check your internet connection and run `python run.py` again.")
        stamp.write_text(wanted)
    # Hand over to the environment's Python.
    try:
        sys.exit(subprocess.call([str(python), str(Path(__file__).resolve()), *sys.argv[1:]]))
    except KeyboardInterrupt:
        sys.exit(0)


# --- 2. .env ---------------------------------------------------------------

def read_env() -> dict[str, str]:
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def append_env(lines: list[str]) -> None:
    existing = ENV_FILE.read_text(encoding="utf-8-sig") if ENV_FILE.exists() else ""
    with open(ENV_FILE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(existing.rstrip("\n") + ("\n" if existing.strip() else ""))
        fh.write("\n".join(lines) + "\n")


def ensure_env() -> None:
    env = read_env()
    additions = []
    if not env.get("SECRET_KEY"):
        additions.append("# Encrypts Spotify tokens and signs sessions. Keep it secret; changing it signs everyone out.")
        additions.append(f"SECRET_KEY={secrets.token_urlsafe(48)}")
    if not (env.get("SPOTIFY_CLIENT_ID") and env.get("SPOTIFY_CLIENT_SECRET")) and sys.stdin.isatty():
        say()
        say("Sonus needs a Spotify app to sign you in. If you don't have one yet:")
        say("  1. Open https://developer.spotify.com/dashboard and click Create app.")
        say("  2. Add this Redirect URI:  http://127.0.0.1:8000/api/auth/callback")
        say("  3. Tick 'Web API', save, then open the app's Settings.")
        say()
        client_id = input("  Paste the Client ID (or press Enter to do it later): ").strip()
        if client_id:
            client_secret = input("  Paste the Client secret: ").strip()
            additions += [f"SPOTIFY_CLIENT_ID={client_id}", f"SPOTIFY_CLIENT_SECRET={client_secret}"]
    if additions:
        append_env(additions)
        say("- Saved settings to .env")


# --- 3. Database ---------------------------------------------------------------

def prepare_database(explicit: Path | None = None) -> None:
    sys.path.insert(0, str(ROOT / "backend"))
    from sonus import db
    from sonus.services import dbimport

    db.init_db()
    candidate = explicit or IMPORT_DB
    if explicit and not dbimport.is_classic_db(explicit):
        fail(f"{explicit} isn't a Sonus database in the classic format. Import it on the Data page instead.")
    if candidate.exists() and dbimport.is_classic_db(candidate):
        with db.connect() as conn:
            needed = dbimport.needs_import(conn)
        if needed:
            say(f"- Importing your history from {candidate.name} (the original file is left untouched)...")
            dbimport.import_classic(candidate, echo=lambda m: say(m))
        elif explicit:
            say("- This database already has history, so nothing was migrated.")


# --- 4. Frontend -------------------------------------------------------------------

def check_frontend() -> None:
    dist = ROOT / "frontend" / "dist" / "index.html"
    if dist.exists():
        return
    npm = "npm.cmd" if WINDOWS else "npm"
    say("- The web interface isn't built yet; building it with npm...")
    try:
        ok = subprocess.call([npm, "install"], cwd=ROOT / "frontend") == 0 and subprocess.call([npm, "run", "build"], cwd=ROOT / "frontend") == 0
    except FileNotFoundError:
        ok = False
    if not ok:
        say("  ! Couldn't build the interface (Node.js is needed for that). The API still runs at /api/docs.")


# --- main -------------------------------------------------------------------------

def main() -> None:
    args = sys.argv[1:]
    ensure_venv_and_reexec()
    ensure_env()

    if args[:1] == ["import"]:
        if len(args) < 2:
            fail("Usage: python run.py import PATH\\TO\\sonus.db")
        prepare_database(Path(args[1]).expanduser().resolve())
        return

    prepare_database()
    check_frontend()

    import uvicorn
    from sonus.config import settings

    url = settings.base_url
    say()
    say(f"  Sonus is running at {url}")
    if not settings.spotify_configured:
        say("  ! Spotify isn't configured yet: add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET to .env, then restart.")
    say("  Press Ctrl+C to stop.")
    say()

    if "--no-browser" not in args and args[:1] != ["dev"]:
        import threading
        import webbrowser

        threading.Timer(1.5, lambda: webbrowser.open(url)).start()

    try:
        uvicorn.run(
            "sonus.main:app",
            host=settings.host,
            port=settings.port,
            app_dir=str(ROOT / "backend"),
            reload=args[:1] == ["dev"],
            reload_dirs=[str(ROOT / "backend")] if args[:1] == ["dev"] else None,
            log_level="info",
        )
    except OSError as exc:
        fail(f"Couldn't start on port {settings.port} ({exc}). Is Sonus already running? Set PORT in .env to use another port.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
