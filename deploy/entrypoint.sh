#!/bin/sh
# Container start: fix ownership of the data disk (Fly volumes and fresh
# Docker bind mounts start out owned by root), then drop root and start Sonus.
set -e
mkdir -p "${DATA_DIR:-/data}"
chown -R sonus:sonus "${DATA_DIR:-/data}" 2>/dev/null || true
exec setpriv --reuid=sonus --regid=sonus --init-groups \
  uvicorn sonus.main:app --app-dir backend --host "${HOST:-0.0.0.0}" --port "${PORT:-8080}" \
  --proxy-headers --forwarded-allow-ips='*' --workers 1
