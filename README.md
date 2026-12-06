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

## Files

`index.html`, `styles.css`, `app.js`, `sw.js`, `manifest.webmanifest`, `icon.svg`, `icon-192.png`, `icon-512.png`, `apple-touch-icon.png`.
