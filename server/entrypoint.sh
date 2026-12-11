#!/bin/sh
# Runs as root: refresh yt-dlp, fix directory ownership, then drop privileges.
PUID="${PUID:-1000}"
PGID="${PGID:-1000}"
DOWNLOAD_DIR="${DOWNLOAD_DIR:-/downloads}"
DATA_DIR="${DATA_DIR:-/data}"

# YouTube breaks old yt-dlp versions often; never fail the start if offline.
pip install -U --no-cache-dir "yt-dlp[default]" >/dev/null 2>&1 \
  && echo "yt-dlp updated" || echo "yt-dlp update skipped (offline?)"

mkdir -p "$DOWNLOAD_DIR" "$DATA_DIR" "$DATA_DIR/home"
chown "$PUID:$PGID" "$DOWNLOAD_DIR" "$DATA_DIR"
chown -R "$PUID:$PGID" "$DATA_DIR/home"
# data dir content (jobs.json) must be writable too
chown "$PUID:$PGID" "$DATA_DIR"/* 2>/dev/null || true

# Writable HOME for deno / yt-dlp caches
export HOME="$DATA_DIR/home"
export XDG_CACHE_HOME="$HOME/.cache"

exec setpriv --reuid="$PUID" --regid="$PGID" --init-groups python /app/app.py
