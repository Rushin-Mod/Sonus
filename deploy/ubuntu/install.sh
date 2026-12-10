#!/usr/bin/env bash
# Sonus installer for Ubuntu. Run from the Sonus folder:
#
#     bash deploy/ubuntu/install.sh
#
# Safe to run again: it only does what isn't done yet.
#   1. installs Docker
#   2. creates .env (asks for your Spotify app's Client ID and secret)
#   3. stops the PC from sleeping, so Sonus can sync around the clock
#   4. publishes Sonus over HTTPS with Tailscale Funnel (free, no domain needed)
#   5. builds and starts Sonus; it restarts by itself after crashes and reboots

set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT="$(pwd)"

bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }

if [ "$(id -u)" -eq 0 ]; then
  echo "Run this as your normal user (not with sudo). It asks for your password when needed."
  exit 1
fi

# ---------------------------------------------------------------- 1. Docker
bold "1/5  Docker"
if ! command -v docker >/dev/null 2>&1; then
  info "Installing Docker (a few minutes)..."
  curl -fsSL https://get.docker.com | sudo sh
fi
sudo systemctl enable --now docker >/dev/null
DOCKER="docker"
if ! docker info >/dev/null 2>&1; then
  sudo usermod -aG docker "$USER" || true
  DOCKER="sudo docker"   # group membership applies from your next login
fi
info "Docker is ready."

# ---------------------------------------------------------------- 2. .env
bold "2/5  Settings"
touch .env
get_env() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- | tr -d '"' || true; }
set_env() {
  if grep -qE "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi
}
if [ -z "$(get_env SPOTIFY_CLIENT_ID)" ] || [ -z "$(get_env SPOTIFY_CLIENT_SECRET)" ]; then
  info "Open https://developer.spotify.com/dashboard, click your Sonus app, then Settings."
  read -rp "  Client ID: " cid
  read -rp "  Client secret: " csecret
  set_env SPOTIFY_CLIENT_ID "$cid"
  set_env SPOTIFY_CLIENT_SECRET "$csecret"
fi
if [ -z "$(get_env SECRET_KEY)" ]; then
  set_env SECRET_KEY "$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
  info "Created a secret key."
fi
chmod 600 .env
mkdir -p data
info "Settings are in $ROOT/.env"

# ---------------------------------------------------------------- 3. never sleep
bold "3/5  Keeping the PC awake"
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target >/dev/null 2>&1 || true
sudo mkdir -p /etc/systemd/logind.conf.d
printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nHandleLidSwitchDocked=ignore\nIdleAction=ignore\n' \
  | sudo tee /etc/systemd/logind.conf.d/sonus-stay-awake.conf >/dev/null
info "Sleep and suspend are off. Closing a laptop lid no longer suspends it."

# ---------------------------------------------------------------- 4. HTTPS
bold "4/5  Making Sonus reachable over HTTPS"
info "Spotify only allows sign-in through https:// addresses (or 127.0.0.1 on the same PC)."
info "Tailscale Funnel gives this PC a free https://….ts.net address with no domain or router setup."
read -rp "  Set up Tailscale Funnel now? [Y/n] " answer
if [[ ! "$answer" =~ ^[Nn] ]]; then
  if ! command -v tailscale >/dev/null 2>&1; then
    curl -fsSL https://tailscale.com/install.sh | sudo sh
  fi
  if ! tailscale status >/dev/null 2>&1; then
    info "A sign-in link appears below. Open it in a browser and sign in (Google, Microsoft or GitHub)."
    sudo tailscale up
  fi
  info "If Tailscale prints a link to enable Funnel, open it, approve, then come back."
  sudo tailscale funnel --bg localhost:8000
  host="$(sudo tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')"
  set_env PUBLIC_URL "https://$host"
  info "Sonus's address: https://$host"
else
  info "Skipped. Sonus will only work in a browser on this PC, at http://127.0.0.1:8000."
fi

# ---------------------------------------------------------------- 5. start
bold "5/5  Building and starting Sonus"
$DOCKER compose up -d --build
for _ in $(seq 1 30); do
  curl -fs http://127.0.0.1:8000/api/health >/dev/null 2>&1 && break
  sleep 2
done
if curl -fs http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
  info "Sonus is running and will start again by itself after reboots."
else
  info "Sonus didn't answer yet. See what happened with:  $DOCKER compose logs --tail 50"
  exit 1
fi

url="$(get_env PUBLIC_URL)"
bold "Done"
if [ -n "$url" ]; then
  info "One last step in the Spotify dashboard (your app → Settings → Edit → Redirect URIs), add:"
  info ""
  info "    $url/api/auth/callback"
  info ""
  info "Save, then open $url and sign in."
else
  info "Open http://127.0.0.1:8000 on this PC and sign in."
fi
