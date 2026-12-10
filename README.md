<div align="center">

<img src="frontend/public/sonus-logo.png" alt="Sonus" width="160" />

# Sonus

**Your complete Spotify listening history, saved forever and turned into insight.**

Sonus continuously records every track you play on Spotify, imports your full
streaming history going back years, and presents it as a fast, private
analytics dashboard you host yourself.

[Features](#features) · [Quick start](#quick-start) · [Deployment](#deployment) · [Configuration](#configuration) · [Architecture](#architecture) · [Development](#development)

</div>

---

## Why Sonus

Spotify's API only remembers your **last 50 plays**. Anything older quietly
disappears unless something saves it in time. Spotify Wrapped comes once a year
and shows a fixed slice of your listening.

Sonus fixes both problems:

- It **syncs automatically every 20 minutes**, so new plays are saved before Spotify forgets them.
- It **imports your Extended Streaming History** export, so your stats cover your entire account history, not just the recent past.
- It **merges both sources** without ever counting a play twice.
- It **runs on your own machine or server**. Your listening data never leaves infrastructure you control.

## Features

### Analytics
- **Overview:** total listening time, plays, unique artists, albums and tracks, days listened, average per active day and skip rate, each compared with the previous period.
- **Listening timeline:** hours or plays per day, week or month, with the bucket size chosen automatically for the date range.
- **Top artists, tracks and albums:** ranked by plays or by listening time, with artwork and links to Spotify. Switch to *Spotify's view* to compare with Spotify's own four-week, six-month and one-year rankings.
- **Patterns:** a weekday × hour heatmap, peak listening hour, current and longest daily streaks, skip rate by hour, devices you listen on, and how often you use shuffle.
- **History:** every play, grouped by day and searchable by track, artist or album.
- **Date ranges:** 7 days, 4 weeks, 6 months, this year, 12 months, all time, or any custom range. Days and hours follow your own time zone.

### Data collection
- **Background sync** of recently played tracks for every user, with automatic retry and rate-limit handling.
- **One-click import** of Spotify's `my_spotify_data.zip` export, individual `Streaming_History_Audio_*.json` files, or a Sonus database backup.
- **Smart de-duplication:** plays from the live API and from exports are matched within a ±3 second window. An export upgrades a live play with its exact play time and details instead of adding a duplicate.
- **Gap detection:** if Sonus was offline long enough for plays to fall out of Spotify's 50-play window, the Data page tells you exactly which period to recover from an export.
- **Lazy enrichment:** artwork and track lengths are fetched in the background and cached.

### Accounts, privacy and security
- **Multi-user.** Each person signs in with their own Spotify account and sees only their own data.
- **Sign in with Spotify** using the OAuth authorization code flow with **PKCE**.
- **Encrypted tokens.** Spotify access and refresh tokens are encrypted at rest.
- **Secure sessions** in HTTP-only, SameSite cookies, with CSRF protection on every state-changing request.
- **Read-only Spotify access.** Sonus requests only `user-read-private`, `user-read-recently-played` and `user-top-read`. It cannot play, modify or post anything.
- **Data ownership.** Every user can export their full history as CSV or permanently delete all their data from the app.
- **Optional invite list** to restrict sign-in to specific Spotify accounts.

### Operations
- **One-command local run** that sets up its own Python environment.
- **Docker image** and Compose file with automatic restarts.
- **Daily database backups** with configurable retention.
- Ready-made setups for **a home Ubuntu server** (with free HTTPS through Tailscale Funnel) and **Fly.io**.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.11+, FastAPI, Uvicorn |
| Database | SQLAlchemy Core: SQLite by default, PostgreSQL supported |
| Spotify integration | httpx, OAuth 2.0 authorization code flow with PKCE |
| Security | `cryptography` (Fernet) for token encryption, hashed session tokens |
| Frontend | React 19, Vite, hand-built SVG charts, Geist typeface |
| Deployment | Docker, Docker Compose, Fly.io, Tailscale Funnel or Cloudflare Tunnel |
| Tests | pytest |

## Quick start

### Prerequisites

- **Python 3.11 or newer** (3.14 is supported).
- A **Spotify account**. While your Spotify app is in Development Mode, its owner needs Premium.
- A **Spotify developer app**, set up below.

Node.js is **not** required. The web interface ships prebuilt in `frontend/dist`.

### 1. Create a Spotify app

1. Open the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and click **Create app**.
2. Add this **Redirect URI** exactly. Spotify doesn't accept `localhost`:
   ```
   http://127.0.0.1:8000/api/auth/callback
   ```
3. Under **Which API/SDKs are you planning to use?**, select **Web API**, then save.
4. Open the app's **Settings** and note the **Client ID** and **Client secret**.
5. Under **User Management**, add the Spotify account of everyone who will sign in.

### 2. Run Sonus

```bash
git clone https://github.com/Rushin-Mod/sonus.git
cd sonus
python run.py
```

> On Windows, use `py run.py` if `python` opens the Microsoft Store.

On the first run, `run.py`:

1. creates a private virtual environment in `.venv` and installs the dependencies;
2. asks for your Spotify Client ID and secret, and writes them to `.env`;
3. generates a `SECRET_KEY` for token encryption and sessions;
4. creates the database in `data/sonus.db`;
5. starts the server and opens **http://127.0.0.1:8000**.

Later runs start in a few seconds. Press **Ctrl+C** to stop.

### 3. Import your full history

1. On Spotify's [Privacy settings](https://www.spotify.com/account/privacy/) page, request **Extended streaming history**.
2. Spotify emails `my_spotify_data.zip` within a few days.
3. In Sonus, open **Data** and drop the zip into the import box.

Imports are idempotent. Run them as often as you like, and nothing is ever counted twice.

## Deployment

Sonus only keeps plays it sees, so it works best on a machine that's always on.
Two guided setups are included.

| | Home server (Ubuntu) | Fly.io |
|---|---|---|
| Guide | [SELF-HOST.md](SELF-HOST.md) | [DEPLOY.md](DEPLOY.md) |
| Cost | Free, apart from electricity | About $3.50 a month |
| HTTPS | Tailscale Funnel (free, no domain needed) or Cloudflare Tunnel | Built in |
| Setup | `bash deploy/ubuntu/install.sh` | `fly launch` then `fly deploy` |
| Restarts on crash and reboot | Yes (Docker `restart: unless-stopped`) | Yes |
| Backups | Daily, to `data/backups/` | Daily, plus Fly volume snapshots |

> **HTTPS is required.** Spotify only accepts `https://` redirect URIs for
> anything other than `127.0.0.1`. Whatever host you use, add
> `https://<your-domain>/api/auth/callback` to your Spotify app's Redirect URIs.

### Any Docker host

```bash
cp .env.example .env        # then fill in the values described below
docker compose up -d --build
```

Mount a persistent volume at `/data`, run exactly **one** instance, and put it
behind an HTTPS reverse proxy. Then set `PUBLIC_URL` to the public address.

## Configuration

All settings are environment variables, read from `.env` in the project root
or from the host's secret store.

| Variable | Required | Default | Description |
|---|---|---|---|
| `SPOTIFY_CLIENT_ID` | ✓ | | Client ID of your Spotify app |
| `SPOTIFY_CLIENT_SECRET` | ✓ | | Client secret of your Spotify app |
| `SECRET_KEY` | ✓ | generated by `run.py` | Encrypts tokens and signs sessions. Keep it secret, and never change it after setup. |
| `PUBLIC_URL` | for servers | `http://127.0.0.1:8000` | Public address of Sonus. An `https://` URL turns on secure cookies. |
| `SPOTIFY_REDIRECT_URI` | | `PUBLIC_URL` + `/api/auth/callback` | Override this if your redirect URI differs |
| `HOST` / `PORT` | | `127.0.0.1` / `8000` | Address the server listens on |
| `DATA_DIR` | | `./data` | Folder for the SQLite database and backups |
| `DATABASE_URL` | | SQLite in `DATA_DIR` | For example `postgresql+psycopg://user:pass@host/sonus` |
| `SYNC_INTERVAL_MINUTES` | | `20` | Background sync interval. `0` turns it off. |
| `BACKUP_KEEP_DAYS` | | `14` | Days of daily backups to keep. `0` turns them off. |
| `ALLOWED_SPOTIFY_IDS` | | | Comma-separated Spotify user IDs allowed to sign in |
| `SESSION_DAYS` | | `30` | How long a sign-in lasts |
| `MAX_UPLOAD_MB` | | `500` | Largest import file accepted |
| `SPOTIFY_USE_PKCE` | | `true` | PKCE on top of the client secret |
| `CORS_ORIGINS` | | | Extra origins, only needed for a separately hosted frontend |

## Architecture

```mermaid
flowchart LR
    U[Browser] -- HTTPS --> P[Tailscale / Cloudflare / Fly proxy]
    P --> A[FastAPI app]
    A -- serves --> F[React UI<br/>frontend/dist]
    A --> D[(SQLite / PostgreSQL)]
    S[Background scheduler] -- every 20 min --> SP[Spotify Web API]
    S --> D
    E[Enrichment worker] -- artwork, track lengths --> SP
    E --> D
    I[Import] -- my_spotify_data.zip --> D
```

### Data model

- **users** stores each person's Spotify account, display name, time zone and sync preference.
- **spotify_tokens** holds one row per user, with the tokens encrypted.
- **sessions** stores hashed session identifiers with an expiry time.
- **artists** and **tracks** form a catalog shared by all users, with cached artwork and track lengths.
- **plays** holds one row per listening event, scoped by `user_id`. Timestamps are stored as UTC epoch milliseconds. Each row records its source (`live` or `archive`) and whether its play time is exact or estimated.
- **sync_runs** is an audit log of every sync and import, including detected gaps.

### How syncing works

1. Every `SYNC_INTERVAL_MINUTES`, the scheduler fetches each user's 50 most recent plays, spacing users apart to respect rate limits.
2. Each play is matched against stored plays of the same track within ±3 seconds. New plays are stored with the track length as an estimated play time.
3. If even the oldest of the 50 returned plays is newer than anything stored, a gap is recorded and shown on the Data page.
4. Importing an export later replaces estimated rows with the exact play time, device, skip and shuffle data.

The Spotify client refreshes tokens under a per-user lock. It retries `401`
once after a refresh, honours `Retry-After` on `429`, and backs off
exponentially on `5xx` and network errors.

### API

The JSON API lives under `/api`, with interactive documentation at
**`/api/docs`** while Sonus is running.

| Area | Endpoints |
|---|---|
| Auth | `GET /api/auth/login`, `GET /api/auth/callback`, `POST /api/auth/logout`, `POST /api/auth/logout-everywhere` |
| Account | `GET` / `PATCH` / `DELETE /api/me`, `GET /api/me/export.csv` |
| Stats | `/api/stats/summary`, `/timeline`, `/top/{artists\|tracks\|albums}`, `/patterns`, `/history` |
| Sync and import | `GET /api/sync/status`, `POST /api/sync/now`, `POST /api/imports`, `GET /api/imports/{id}` |
| Spotify | `GET /api/spotify/top/{artists\|tracks}` |
| System | `GET /api/health`, `GET /api/setup` |

Stats endpoints accept optional `start` and `end` dates (`YYYY-MM-DD`,
inclusive, in the user's time zone). State-changing requests must send the
header `X-Sonus: 1`.

## Project structure

```
sonus/
├── run.py                    One-command launcher: venv, dependencies, .env, server
├── requirements.txt          Pinned runtime dependencies
├── Dockerfile                Production image
├── docker-compose.yml        Self-hosting with automatic restarts
├── fly.toml                  Fly.io configuration
├── deploy/
│   ├── entrypoint.sh         Container entrypoint (drops root privileges)
│   └── ubuntu/install.sh     Guided installer for an Ubuntu home server
├── backend/sonus/
│   ├── main.py               App factory, middleware, static frontend
│   ├── config.py             Settings
│   ├── db.py                 Schema and engine
│   ├── security.py           Encryption, session tokens, PKCE
│   ├── deps.py               Current-user dependency
│   ├── api/                  Routes: auth, me, stats, sync
│   ├── spotify/client.py     Spotify Web API client
│   └── services/
│       ├── plays.py          De-duplication and merging
│       ├── sync.py           Live sync and scheduler
│       ├── importer.py       Streaming history import
│       ├── enrich.py         Background artwork and track lengths
│       ├── stats.py          Statistics (time-zone aware)
│       ├── backup.py         Daily database backups
│       └── catalog.py        Shared artist and track catalog
├── frontend/                 React + Vite app (prebuilt in dist/)
└── tests/                    pytest suite
```

## Development

```bash
# Backend with auto-reload on http://127.0.0.1:8000
python run.py dev

# Frontend with hot reload on http://127.0.0.1:5173 (proxies /api to the backend)
cd frontend
npm install
npm run dev

# Production build of the frontend (output in frontend/dist)
npm run build
```

### Tests

```bash
# Windows
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest

# macOS / Linux
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

The tests cover de-duplication, archive and live merging, per-user isolation,
time-zone-aware statistics, input validation and backups.

## Spotify platform limits

- **Development Mode** allows up to **5 Spotify accounts** per app. Each one
  must be added under *User Management*, and the app owner needs Spotify Premium.
- Opening sign-in to the public requires Spotify's **Extended Quota**, which
  Spotify currently grants only to registered organisations.
- The recently-played endpoint returns at most **50 plays**. Sonus syncs every
  20 minutes to stay well within that window.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `INVALID_CLIENT: Invalid redirect URI` | The redirect URI in the Spotify dashboard must match `PUBLIC_URL/api/auth/callback` exactly, including `https` and with no trailing slash |
| `403` when signing in | Add that Spotify account under *User Management* in the developer dashboard |
| Signed out right after signing in locally | Open `http://127.0.0.1:8000`, not `localhost`. Sonus redirects automatically. |
| `invalid_request` during sign-in | Set `SPOTIFY_USE_PKCE=false` |
| Missing plays for a period | The Data page shows detected gaps. Import a newer Spotify export to fill them. |
| `SECRET_KEY is not set` | Run `python run.py` locally, or set the secret on your server |

## Privacy

Sonus stores listening data only in the database you host. It sends no
telemetry and talks to no third-party service other than Spotify. Each user can
download or permanently delete their data at any time from the **Data** page.

---

<div align="center">
<sub>Sonus is an independent project and is not affiliated with or endorsed by Spotify.</sub>
</div>
