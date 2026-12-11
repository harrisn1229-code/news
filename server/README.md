# news-dl

Small self-hosted YouTube download server for the News app. It does the downloading; the app then pulls each file straight to the phone or Mac that asked for it and deletes the server's copy (unless "Keep a copy on Hyperion1" is on in the app). Personal use only: download things you have the right to keep.

## Setup (UGREEN NAS)

1. **Tailscale admin console**
   - Enable MagicDNS and HTTPS certificates (DNS page).
   - Create an auth key (Settings > Keys; reusable is handy).
2. **Copy this folder to the NAS**, then:
   - `cp .env.example .env`
   - Fill in `TOKEN` (`openssl rand -hex 24`), `TS_AUTHKEY`, `DOWNLOAD_PATH`, `PUID`/`PGID`.
3. **Start it**
   - SSH: `docker compose up -d --build`
   - Or use the UGREEN Docker app: Project > Create, point at this folder's `docker-compose.yml`.
4. **Connect News**
   - URL is `https://news-dl.<tailnet>.ts.net` (see the Tailscale machines list).
   - Paste it and the token into News > Settings > Downloads.
   - LAN test: `http://<nas-ip>:8765/api/health?t=<TOKEN>`
5. **Jellyfin** (optional, with "Keep a copy" on): add `DOWNLOAD_PATH` as a library. Files are in `Videos/` and `Audio/`, organised by channel.

## Playlists

- Paste a playlist link in the Videos tab, then choose All as Video or All as MP3 (one download per video, so retries are per video).
- MP3 playlists land in `Audio/<playlist>/` with track numbers and album tags; video playlists in `Videos/<playlist>/`.
- Limits: `PLAYLIST_MAX` (default 500) videos per playlist, 50 for auto-generated mixes. `MAX_CONCURRENT` (default 3) downloads run at once.

## Troubleshooting

- **YouTube errors / extraction failures**: `docker compose restart news-dl` (yt-dlp updates itself on start).
- **"Sign in to confirm you're not a bot"**: export `cookies.txt` from a logged-in browser, save it as `./data/cookies.txt`, set `COOKIES_FILE=/data/cookies.txt` in `.env`, then `docker compose up -d`.
- **Browser blocked / CORS errors**: check `ALLOW_ORIGIN` matches the app's origin.
- **Logs**: `docker compose logs -f news-dl`
