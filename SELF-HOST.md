# Run Sonus on your own Ubuntu PC

An old PC that stays on is a great Sonus server. It syncs every 20 minutes,
day and night, and you and your friends open it from anywhere at an address
like `https://oldpc.tail1a2b3.ts.net`. It costs nothing beyond electricity.

**You need:**
- a PC with Ubuntu 22.04 or 24.04, connected to the internet (a cable is best);
- your Spotify app's Client ID and Client secret (from https://developer.spotify.com/dashboard);
- about 20 minutes.

There's one installer that does the setup. You'll mostly paste commands and
click two sign-in links.

> **Why the `ts.net` address?** Spotify only lets people sign in through a
> secure `https://` address (or `127.0.0.1` on the same PC). Tailscale Funnel
> gives your PC one for free, with no domain to buy and no router settings to
> change. If you already own a domain, see "Using your own domain" at the end.

---

## 1. Put Sonus on the PC

On the Ubuntu PC, download `Sonus-v2.zip` (or copy it over on a USB stick)
into your **Downloads** folder. Then open **Terminal** (Ctrl+Alt+T) and run:

```bash
cd ~ && unzip -o ~/Downloads/Sonus-v2.zip && cd ~/Sonus
```

If it says `unzip: command not found`, run `sudo apt install -y unzip` first.

## 2. Run the installer

```bash
bash deploy/ubuntu/install.sh
```

It goes through five steps and tells you what it's doing:

1. **Docker.** It installs it and asks for your Ubuntu password once.
2. **Settings.** Paste your Spotify **Client ID**, then your **Client secret**.
   It makes the secret key by itself.
3. **Keeping the PC awake.** Sleep and suspend are turned off, and closing a
   laptop's lid won't suspend it.
4. **HTTPS address.** Press Enter to say yes. Then:
   - A link starting with `https://login.tailscale.com/...` appears. Open it in
     any browser, even on your phone, and sign in with Google, Microsoft or GitHub.
     That creates your free Tailscale account.
   - If a second link appears to **enable Funnel**, open it and click **Enable**.
   - The terminal then continues by itself.
5. **Start.** It builds Sonus, which takes a few minutes the first time, and starts it.

At the end it prints a line like this. **Copy it:**

```
    https://oldpc.tail1a2b3.ts.net/api/auth/callback
```

If anything stops with an error, fix what it says and run the same command
again. The installer skips whatever is already done.

## 3. Add that address to Spotify

1. Open https://developer.spotify.com/dashboard and click your Sonus app.
2. Click **Settings**, then **Edit**.
3. Under **Redirect URIs**, paste the address from step 2 and click **Add**.
   Keep the existing `http://127.0.0.1:8000/...` entry.
4. Scroll down and click **Save**.

## 4. Sign in and bring your history over

You can do this from your **Windows PC**; there's no need to copy files to Ubuntu.

1. Open your `https://….ts.net` address and click **Sign in with Spotify**.
2. Go to **Data** and drop your database into the import box:
   - Sonus 1: the `sonus.db` in your old Sonus folder.
   - Sonus 2 on Windows: stop it first (Ctrl+C), then use `data\sonus.db`.
3. Wait for "Imported … new plays" (under a minute).

Then stop running Sonus on Windows, so only the server syncs.

## 5. Make it survive power cuts (recommended)

Sonus already restarts by itself after a crash or a reboot. To make the PC
**turn itself back on after a power cut**:

1. Restart the PC and press the BIOS key while it boots (often **F2**, **Del** or **F10**).
2. Find **Restore on AC Power Loss** (sometimes **After Power Failure** or
   **AC Recovery**) and set it to **Power On**.
3. Save and exit (usually **F10**).

---

## Everyday use

Run these in Terminal, inside the Sonus folder (`cd ~/Sonus`):

| To… | Command |
|---|---|
| Check it's running | `docker compose ps` |
| See the log | `docker compose logs --tail 100` |
| Restart Sonus | `docker compose restart` |
| Stop / start | `docker compose down` / `docker compose up -d` |
| Install a new version | unzip the new zip over `~/Sonus` (step 1), then `docker compose up -d --build` |

Your history and settings stay safe through updates, because they live in
`~/Sonus/data` and `~/Sonus/.env`.

If `docker` says "permission denied", log out of Ubuntu and back in once (or
put `sudo` in front).

## Backups

Every day Sonus saves a copy of its database to `~/Sonus/data/backups/` and
keeps the last 14 days. You can change that with `BACKUP_KEEP_DAYS` in `.env`.
Those copies protect against mistakes, but not against the disk dying. Now
and then, copy the newest one somewhere else, such as a USB stick or Google Drive.
Two other options:
- In Sonus, **Data → Download my history (CSV)**.
- Keep your Spotify data export zip. It can rebuild everything up to its date.

**To restore a backup:** `docker compose down`, then copy the backup over
`data/sonus.db`, delete `data/sonus.db-wal` and `data/sonus.db-shm`, and run
`docker compose up -d`.

## Friends, and keeping it private

- **Friends:** in the Spotify dashboard, open your app → **User Management** and
  add each friend's name and Spotify email. Development Mode allows up to 5,
  and the app owner needs Premium. Then send them your `ts.net` address. Each
  person sees only their own history.
- **Just you, not public:** use Tailscale **Serve** instead of Funnel. Then only
  devices signed in to your Tailscale account can open Sonus. Install the
  Tailscale app on your phone and PC, then run:

  ```bash
  sudo tailscale funnel reset
  sudo tailscale serve --bg localhost:8000
  ```

  The address stays the same.

## Using your own domain (optional)

If you own a domain, such as `example.com`, on Cloudflare, a free Cloudflare
Tunnel can serve Sonus at something like `https://sonus.example.com` instead:

1. In the Cloudflare dashboard, go to **Zero Trust → Networks → Tunnels → Create
   a tunnel → Cloudflared**, and run the install command it shows on the Ubuntu PC.
2. Add a **Public hostname**: `sonus.example.com` → service `http://localhost:8000`.
3. In `~/Sonus/.env`, set `PUBLIC_URL=https://sonus.example.com`, then run `docker compose up -d`.
4. Add `https://sonus.example.com/api/auth/callback` in the Spotify dashboard.

Cloudflare's free "quick tunnels" (`trycloudflare.com`) won't work, because
their address changes on every restart and Spotify needs a fixed one.

## If something goes wrong

- **The installer stopped at Tailscale.** Run `sudo tailscale up`, open the
  link, and then run the installer again.
- **The `ts.net` address doesn't load.** Check that `sudo tailscale funnel status`
  shows `localhost:8000`, and that `docker compose ps` shows Sonus as running.
  New Funnel addresses can take a few minutes to start working.
- **Spotify says "Invalid redirect URI".** The address in the Spotify dashboard
  must be exactly `https://YOUR-ADDRESS.ts.net/api/auth/callback`.
- **Spotify says 403 or "not registered".** Add that Spotify account under User Management.
- **Sign-in fails with `invalid_request`.** Add `SPOTIFY_USE_PKCE=false` to `.env`, then run `docker compose up -d`.
