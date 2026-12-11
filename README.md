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

The Videos tab downloads YouTube videos (MP4) and audio (MP3), one at a time or whole playlists, straight to the device you tap on. A static page can't fetch YouTube itself, so a small yt-dlp server on Hyperion1 (`server/`, Docker + Tailscale HTTPS) does the downloading in the background. Setup steps are in `server/README.md`.

- **Straight to the device**: anything started on a device comes to that device once the server has it, and the server's copy is then deleted.
  - iPhone: a bar appears ("12 ready on this phone · Save 12 MP3s"); one tap opens the share sheet for the whole batch (Save Videos → Photos, Save to Files). iOS only opens it from a tap. Videos and MP3s are separate batches.
  - Mac: saved to Downloads automatically.
- **Settings → Downloads**: server URL (`https://news-dl.<tailnet>.ts.net`), token, video quality (480p / 720p / 1080p / Best), and **Keep a copy on Hyperion1** (off by default; on = also build a library on the NAS for Jellyfin). Stored on this device only, never synced.
- **Videos tab**: search YouTube or paste a video or playlist link. Playlists get **All as Video** / **All as MP3**. Progress is live; a playlist is grouped into one row.
- **Release sheet**: top YouTube matches for the release with Video / MP3 buttons. **Artist page**: a Videos button searches YouTube for the artist.
- Items still on the server can be played (streamed) or saved again from the list.

## Files

`index.html`, `styles.css`, `app.js`, `sw.js`, `manifest.webmanifest`, `icon.svg`, `icon-192.png`, `icon-512.png`, `apple-touch-icon.png`. Download server: `server/`.
