# News

Follow musical artists and see when they release new music. Installable PWA (iPhone home screen, Mac), no build step.

Live: https://harrisn1229-code.github.io/news/

Data comes from the Deezer public API (JSONP). Everything is stored locally in `localStorage` (`news.v1`).

## Sync

Optional GitHub sync via the contents API. In Settings enter a token (repo contents read/write), owner (`harrisn1229-code`), repo (`news-data`) and path (`data.json`). The app syncs on open and 3 seconds after any follow, unfollow, seen or settings change. Only follows, unfollowed, seen and settings are synced, never the cache or the token.

The data file is `news-data/data.json`:

```json
{
  "follows": [{ "id": 12345, "name": "Artist" }],
  "unfollowed": {},
  "seen": [],
  "settings": { "months": 6, "showCompilations": false },
  "updatedAt": "..."
}
```

Artists can be added by editing the file: `{id, name}` is enough (id is the Deezer artist id). Missing fields (picture, followedAt) are filled on the next refresh, and an externally added artist's existing releases are not treated as new.

## Videos (YouTube downloads)

The Videos tab downloads YouTube videos (MP4) and audio (MP3), one at a time or whole playlists. A static page can't fetch YouTube itself, so the downloading is done by a small yt-dlp server on Hyperion1 (`server/`, Docker + Tailscale HTTPS). Setup steps are in `server/README.md`.

- **Settings → Downloads**: server URL (`https://news-dl.<tailnet>.ts.net`), token, video quality (480p / 720p / 1080p / Best). Stored on this device only, never synced.
- **Videos tab**: search YouTube or paste a video or playlist link. Playlists get **All as Video** / **All as MP3**. Downloads show live progress; a playlist is grouped into one row.
- **Release sheet**: shows the top YouTube matches for the release with Video / MP3 buttons. **Artist page**: a Videos button searches YouTube for the artist.
- **Play** streams from the NAS. **Save** puts a copy on the device: on iPhone it downloads, then **Save now** opens the share sheet (Save Video to Photos, or Save to Files); on a Mac it's a normal download.
- Files stay on the NAS in `Videos/` and `Audio/` (by channel, or by playlist with track numbers), so Jellyfin can index them.

## Files

`index.html`, `styles.css`, `app.js`, `sw.js`, `manifest.webmanifest`, `icon.svg`, `icon-192.png`, `icon-512.png`, `apple-touch-icon.png`. Download server: `server/`.
