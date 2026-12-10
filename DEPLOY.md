# Put Sonus online with Fly.io

Run on a server, Sonus syncs every 20 minutes around the clock, even when
your PC is off, and you can open it from any device at
`https://YOUR-APP.fly.dev`. It costs about **$3.50 a month**: a small machine
that never sleeps, plus a 1 GB disk with daily backups.

It takes about 15 minutes. Wherever you see `sonus-rushin` below, use the app
name you pick in step 2.

---

## 1. Create a Fly.io account and install its tool

1. Go to https://fly.io/app/sign-up and sign up. Fly asks for a card to prevent abuse.
2. Open **PowerShell** (Start menu → type "PowerShell" → Enter) and paste:

   ```powershell
   iwr https://fly.io/install.ps1 -useb | iex
   ```

3. **Close PowerShell and open it again**, so the new `fly` command is found.
4. Sign in:

   ```powershell
   fly auth login
   ```

   A browser tab opens. Click **Continue**, then go back to PowerShell.

## 2. Create the app

In PowerShell, go to your unzipped Sonus folder. For example, if it's in Downloads:

```powershell
cd "$HOME\Downloads\Sonus"
```

Then create the app. Pick a name that's yours; it becomes your web address:

```powershell
fly launch --copy-config --no-deploy --ha=false --name sonus-rushin --region bom
```

`bom` is Mumbai. Run `fly platform regions` to see others. If the name is
taken, try another, such as `sonus-rushin-2`.

Create the disk where your history lives:

```powershell
fly volumes create sonus_data --region bom --size 1 --yes
```

## 3. Add the web address to your Spotify app

1. Open https://developer.spotify.com/dashboard and click your Sonus app.
2. Click **Settings**, then **Edit**.
3. Under **Redirect URIs**, add the following and click **Add**:

   ```
   https://sonus-rushin.fly.dev/api/auth/callback
   ```

   Keep the existing `http://127.0.0.1:8000/...` entry, so Sonus still works on your PC.
4. Scroll down and click **Save**.

While you're there, copy the **Client ID**, and click **View client secret** to copy it too. You need both next.

## 4. Give the server its secrets

First make a fresh secret key, and copy what it prints:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Then set everything in one command. Replace the four values, and keep the quotes:

```powershell
fly secrets set `
  SPOTIFY_CLIENT_ID="paste-client-id" `
  SPOTIFY_CLIENT_SECRET="paste-client-secret" `
  SECRET_KEY="paste-the-key-you-just-made" `
  PUBLIC_URL="https://sonus-rushin.fly.dev"
```

Secrets are stored encrypted by Fly and never appear in the code. Don't change
`SECRET_KEY` later: it encrypts everyone's Spotify sign-ins.

## 5. Deploy

```powershell
fly deploy --ha=false
```

The first deploy takes a few minutes. When it finishes, check that exactly
one machine is running:

```powershell
fly status
```

If it lists two machines, run `fly scale count 1 --yes`. Sonus must run as a
single machine, because the background sync and the database live inside it.

## 6. Sign in and bring your history over

1. Open https://sonus-rushin.fly.dev and click **Sign in with Spotify**.
2. Go to **Data** and drop your database file in the import box:
   - If you still use **Sonus 1**: the `sonus.db` in your old Sonus folder.
   - If you ran **Sonus 2** on your PC: first stop it (Ctrl+C), then use `data\sonus.db` in that folder.
3. Wait for "Imported … new plays". About 66,000 plays take under a minute.

You can safely import the same file again, or your Spotify data export later. Plays are never doubled.

Once this works, stop running Sonus on your PC, so only the server syncs.

---

## Everyday use

| To… | Run (in the Sonus folder) |
|---|---|
| See the server's log | `fly logs` |
| Check it's up | `fly status` |
| Ship a new version | `fly deploy --ha=false` |
| Restart it | `fly machine restart` |
| See the backups | `fly volumes snapshots list sonus_data` (Fly snapshots the disk daily and keeps 14 days) |

You can also download your whole history as CSV from **Data** at any time.

## Inviting friends

1. In the Spotify dashboard, open your app → **User Management** and add their
   name and Spotify email. Development Mode allows up to 5 accounts, and the app
   owner needs Premium.
2. Send them `https://sonus-rushin.fly.dev`. Each person gets their own private history.
3. Optional: only let specific accounts in at all:
   `fly secrets set ALLOWED_SPOTIFY_IDS="yourid,friendid"`

To let anyone sign in, Spotify would have to grant your app Extended Quota.
As of 2026, they only grant it to registered businesses.

## If something goes wrong

- **"INVALID_CLIENT: Invalid redirect URI" from Spotify**: the address in step 3
  doesn't match `https://YOUR-APP.fly.dev/api/auth/callback` exactly.
- **"Spotify refused access (403)"**: that Spotify account isn't in User Management.
- **The site doesn't load**: run `fly logs` and look for `ERROR`. A missing secret is named there.
- **Sign-in fails with `invalid_request`**: run `fly secrets set SPOTIFY_USE_PKCE=false`.
