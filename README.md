# Sonus

Your Spotify listening history, all of it, in one place. Sonus imports your
full Spotify data export, then keeps saving new plays automatically, and turns
them into stats: top artists, tracks and albums for any date range, when you
listen, your streaks and skips, and a searchable history of every play.

![Sonus logo](frontend/public/sonus-logo.png)

## Run it

You need **Python 3.11 or newer** (3.14 is fine). Nothing else.

```
python run.py
```

On Windows, if `python` opens the Microsoft Store, use `py run.py`.

The first run takes about a minute. It creates a private Python environment in
`.venv`, installs what Sonus needs, asks for your Spotify app's Client ID and
secret, and opens http://127.0.0.1:8000. Every later run starts in seconds.
Stop it with Ctrl+C.

### Coming from Sonus 1

Copy two files from your old Sonus folder into this one, then run `python run.py`:

- `.env` (your Spotify Client ID and secret)
- `sonus.db` (your history)

Sonus moves your history into `data/sonus.db` on first start. The old
`sonus.db` is only read, never changed, so it stays as your backup. Your old
Spotify sign-in carries over too. If your old database lives somewhere else:

```
python run.py migrate "C:\path\to\old\Sonus\sonus.db"
```

### Spotify app setup (once)

1. Open https://developer.spotify.com/dashboard and create an app (or reuse your Sonus 1 app).
2. Add the Redirect URI `http://127.0.0.1:8000/api/auth/callback` exactly. Spotify doesn't accept `localhost`.
3. Tick **Web API**.
4. In **User Management**, add the Spotify account of everyone who should be able to sign in.

## Getting your full history

Spotify's live API only remembers your **last 50 plays**. Sonus saves them
every 20 minutes while it runs, but anything older has to come from a data export:

1. On https://www.spotify.com/account/privacy/ request **Extended streaming history**.
2. Spotify emails `my_spotify_data.zip` within a few days.
3. In Sonus, open **Data** and drop the zip in. The same box also takes a `sonus.db`
   from Sonus 1 or from another Sonus 2 install, and merges it into your account.

Importing is safe to repeat. Plays Sonus already has are recognised (within
±3 seconds) and upgraded with the exact play time from the export, never doubled.

If your PC is off for a long stretch, more than about 50 songs' worth of
listening, those plays can only come back through a new export. The **Data**
page tells you when that happened.

## What's inside

```
run.py                  one-command launcher (venv, packages, .env, migration, server)
Dockerfile, docker-compose.yml, fly.toml, deploy/   server setups (see SELF-HOST.md, DEPLOY.md)
backend/sonus/
  main.py               FastAPI app: JSON API under /api, the built UI everywhere else
  config.py             settings from .env
  db.py                 schema (SQLAlchemy Core); SQLite by default, Postgres via DATABASE_URL
  security.py           token encryption, session ids, PKCE
  deps.py               the signed-in user for each request
  spotify/client.py     Spotify API client: per-user tokens, refresh lock, 429/5xx backoff
  services/
    plays.py            de-duplication and archive/live merging
    sync.py             live sync and the background scheduler
    importer.py         Spotify data export import
    enrich.py           artwork and track lengths, fetched lazily in the background
    stats.py            statistics, grouped in each user's own time zone
    legacy.py           Sonus 1 database upgrade, and sonus.db uploads
    backup.py           daily SQLite backups
  api/                  HTTP routes (auth, me, stats, sync)
frontend/               React + Vite UI (prebuilt into frontend/dist)
tests/                  pytest suite
```

API docs are at http://127.0.0.1:8000/api/docs while Sonus runs.

## Several users and going public

Sonus 2 is multi-user. Each person signs in with Spotify, gets their own
history, and their tokens are stored encrypted. Sessions are HTTP-only cookies,
state-changing calls need a custom header (CSRF protection), and sign-in uses
PKCE on top of the client secret. Everyone can export their history as CSV or
delete all their data from the **Data** page.

Spotify's limits as of 2026:

- **Development Mode**: up to 5 Spotify accounts, which you add under User
  Management, and the app owner needs Premium. That's enough for you and a few friends.
- **Extended Quota** is needed to open sign-in to anyone. Spotify currently
  grants it only to established businesses, so plan for Development Mode.

**To run Sonus around the clock**, pick one:

- **Your own Ubuntu PC:** follow [SELF-HOST.md](SELF-HOST.md). It's free, uses one installer, and gets HTTPS from Tailscale Funnel.
- **Fly.io:** follow [DEPLOY.md](DEPLOY.md). It costs about $3.50 a month, step by step.

 On any other Docker host, use the `Dockerfile`
with a persistent disk mounted at `/data` and these settings:

```
PUBLIC_URL=https://sonus.example.com          # also turns on secure cookies
SPOTIFY_REDIRECT_URI=https://sonus.example.com/api/auth/callback
SECRET_KEY=...                                 # a long random string; never change it
DATABASE_URL=postgresql+psycopg://user:pass@host/sonus   # recommended with several users (pip install psycopg[binary])
ALLOWED_SPOTIFY_IDS=you,friend1,friend2       # optional invite list
```

An always-on host also means sync never misses plays while your PC is off.

## Development

```
python run.py dev                    # backend with auto-reload on :8000
cd frontend && npm install && npm run dev   # UI with hot reload on http://127.0.0.1:5173
npm run build                        # rebuild frontend/dist
.venv/Scripts/python -m pip install pytest && .venv/Scripts/python -m pytest   # (bin/ on macOS/Linux)
```
