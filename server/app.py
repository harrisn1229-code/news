#!/usr/bin/env python3
"""news-dl: tiny self-hosted YouTube download server (stdlib HTTP + yt-dlp).

Backend for the static "News" PWA. Personal use only. See README.md.
All yt-dlp access is isolated in run_search() and run_download() so tests can replace them.
"""
import glob
import hmac
import json
import logging
import mimetypes
import os
import queue
import re
import secrets
import shutil
import signal
import sys
import threading
import time
import types
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yt_dlp

log = logging.getLogger("news-dl")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ACTIVE = ("queued", "downloading", "processing")
MIME = {".mp4": "video/mp4", ".m4a": "audio/mp4", ".mp3": "audio/mpeg",
        ".webm": "video/webm", ".mkv": "video/x-matroska"}
CHUNK = 1024 * 1024

S = types.SimpleNamespace()  # runtime settings, filled by configure()
STORE = None                 # the Store instance, created by init()
_search_cache, _search_lock = {}, threading.Lock()
_playlist_cache = {}         # list id -> (timestamp, meta, items)


def configure(token, port=8765, download_dir="/downloads", data_dir="/data",
              allow_origin="https://harrisn1229-code.github.io,http://localhost:8000",
              max_concurrent=3, cookies_file="", playlist_max=500):
    S.token, S.port = token, int(port)
    S.download_dir, S.data_dir = os.path.abspath(download_dir), os.path.abspath(data_dir)
    S.origins = [o.strip().rstrip("/") for o in allow_origin.split(",") if o.strip()]
    S.max_concurrent, S.cookies_file = max(1, int(max_concurrent)), cookies_file
    S.playlist_max = max(1, int(playlist_max))


def configure_from_env():
    e = os.environ.get
    configure(e("TOKEN", "").strip(), e("PORT", "8765"), e("DOWNLOAD_DIR", "/downloads"),
              e("DATA_DIR", "/data"), e("ALLOW_ORIGIN", "https://harrisn1229-code.github.io,http://localhost:8000"),
              e("MAX_CONCURRENT", "3"), e("COOKIES_FILE", "").strip(), e("PLAYLIST_MAX", "500"))


def now_ms():
    return int(time.time() * 1000)


# --------------------------------------------------------------------------- helpers
def clean_error(msg):
    """Last useful line of an error, without ANSI codes / 'ERROR: ' prefix, max 300 chars."""
    lines = [l.strip() for l in ANSI_RE.sub("", str(msg)).splitlines() if l.strip()]
    line = lines[-1] if lines else "Unknown error"
    if line.startswith("ERROR:"):
        line = line[6:].strip()
    return line[:300]


def video_id_from_url(url):
    try:
        u = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    parts = [p for p in u.path.split("/") if p]
    cand = None
    if host == "youtu.be" and parts:
        cand = parts[0]
    elif host == "youtube.com" or host.endswith(".youtube.com"):
        if u.path == "/watch":
            cand = (urllib.parse.parse_qs(u.query).get("v") or [None])[0]
        elif len(parts) >= 2 and parts[0] in ("shorts", "embed", "live", "v"):
            cand = parts[1]
    return cand if cand and ID_RE.match(cand) else None


def list_id_from_url(url):
    """Playlist id from a http(s) URL's list= param, else None."""
    try:
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https"):
            return None
        lid = (urllib.parse.parse_qs(u.query).get("list") or [""])[0]
    except ValueError:
        return None
    return lid if re.fullmatch(r"[A-Za-z0-9_-]+", lid) else None


def playlist_cap(lid):
    return 50 if lid.startswith("RD") else S.playlist_max  # auto-generated mixes are endless


def safe_folder(title):
    """Playlist title -> single path component, escaped for use inside an outtmpl."""
    name = yt_dlp.utils.sanitize_filename(title or "", restricted=False)
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:100].strip(" .")
    return (name or "Playlist").replace("%", "%%")


def thumb_url(vid):
    return f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg" if vid else None


def call_with_timeout(fn, seconds, *args):
    """Run fn in a daemon thread; give up waiting after `seconds` so a hung yt-dlp can't wedge a request."""
    box = {}

    def target():
        try:
            box["v"] = fn(*args)
        except BaseException as e:  # noqa: BLE001
            box["e"] = e
    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(seconds)
    if t.is_alive():
        raise TimeoutError("Timed out")
    if "e" in box:
        raise box["e"]
    return box["v"]


class JobCancelled(Exception):
    pass


class YdlLogger:
    """Routes yt-dlp output to the python logger."""
    def debug(self, m):
        log.debug("yt-dlp: %s", m)
    info = debug

    def warning(self, m):
        log.warning("yt-dlp: %s", m)

    def error(self, m):
        log.error("yt-dlp: %s", m)


# --------------------------------------------------------------------------- yt-dlp (isolated)
def build_args(kind, quality, job=None):
    args = ["--no-playlist", "--windows-filenames", "--embed-metadata", "--embed-thumbnail",
            "--no-mtime", "--newline", "--no-progress", "-P", S.download_dir]
    if S.cookies_file and os.path.isfile(S.cookies_file):
        args += ["--cookies", S.cookies_file]
    who = "%(channel,uploader|Unknown)s/%(title).150B [%(id)s].%(ext)s"
    if job and job.get("playlistId"):  # one folder per playlist, numbered so albums stay in order
        width = 3 if (job.get("_plCount") or 0) >= 100 else 2
        who = (f"{safe_folder(job.get('playlistTitle'))}/{int(job.get('playlistIndex') or 0):0{width}d}"
               " - %(title).150B [%(id)s].%(ext)s")
    if kind == "mp3":
        return args + ["-o", f"Audio/{who}", "-f", "ba/b", "-x", "--audio-format", "mp3",
                       "--audio-quality", "0", "--convert-thumbnails", "jpg"]
    h = "" if quality == "best" else f"[height<={quality}]"
    fmt = (f"bv*[vcodec^=avc1]{h}+ba[ext=m4a]/b[ext=mp4]{h}/bv*{h}+ba/b{h}/b")
    return args + ["-o", f"Videos/{who}", "-f", fmt, "--merge-output-format", "mp4", "--embed-chapters"]


def item_from_entry(e):
    vid = e.get("id")
    if not isinstance(vid, str) or not ID_RE.match(vid):
        return None  # channel / playlist / junk
    dur, views = e.get("duration"), e.get("view_count")
    return {"id": vid, "title": e.get("title") or "", "channel": e.get("channel") or e.get("uploader") or "",
            "duration": int(dur) if isinstance(dur, (int, float)) else None,
            "thumbnail": thumb_url(vid), "url": f"https://www.youtube.com/watch?v={vid}",
            "views": int(views) if isinstance(views, (int, float)) else None}


def run_search(q, n):
    """Return a list of Items for a text query or a single video URL."""
    opts = {"quiet": True, "logger": YdlLogger(), "skip_download": True, "noplaylist": True,
            "socket_timeout": 15}
    if S.cookies_file and os.path.isfile(S.cookies_file):
        opts["cookiefile"] = S.cookies_file
    is_url = re.match(r"https?://", q, re.I) is not None
    if not is_url:
        opts["extract_flat"] = "in_playlist"
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(q if is_url else f"ytsearch{n}:{q}", download=False)
    entries = [info] if is_url else (info or {}).get("entries") or []
    return [it for it in (item_from_entry(e) for e in entries if e) if it]


def run_playlist(url):
    """Expand a playlist flat (fast). Returns (meta, items); meta = id,title,channel,url."""
    lid = list_id_from_url(url)
    # Normal playlists use the canonical URL; mixes only resolve from the original watch URL.
    target = url if lid.startswith("RD") else f"https://www.youtube.com/playlist?list={lid}"
    opts = {"quiet": True, "logger": YdlLogger(), "skip_download": True, "extract_flat": "in_playlist",
            "noplaylist": False, "playlistend": playlist_cap(lid), "socket_timeout": 15}
    if S.cookies_file and os.path.isfile(S.cookies_file):
        opts["cookiefile"] = S.cookies_file
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(target, download=False) or {}
    items = [it for it in (item_from_entry(e) for e in info.get("entries") or [] if e)
             if it and it["title"] not in ("[Private video]", "[Deleted video]")]
    meta = {"id": lid, "title": info.get("title") or "Playlist",
            "channel": info.get("channel") or info.get("uploader"),
            "url": f"https://www.youtube.com/playlist?list={lid}"}
    return meta, items


def run_download(job, on_progress, on_status, is_cancelled, on_info=None):
    """Download job['url'] and return the absolute path of the final file."""
    state = {"done": 0, "final": None, "info_sent": False}

    def progress_hook(d):
        if is_cancelled():
            raise JobCancelled()
        info = d.get("info_dict") or {}
        if on_info and not state["info_sent"] and info.get("title"):
            state["info_sent"] = True
            on_info({"title": info.get("title"), "channel": info.get("channel") or info.get("uploader"),
                     "duration": info.get("duration"), "thumbnail": thumb_url(info.get("id"))})
        streams = len(info.get("requested_formats") or []) or 1  # video+audio download separately
        if d["status"] == "finished":
            state["done"] += 1
            on_progress(min(state["done"], streams) / streams, None, None)
        elif d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            frac = (d.get("downloaded_bytes") or 0) / total if total else 0
            overall = (min(state["done"], streams - 1) + min(frac, 1)) / streams
            on_progress(min(overall, 0.99), d.get("speed"), d.get("eta"))

    def pp_hook(d):
        if is_cancelled():
            raise JobCancelled()
        if d["status"] == "started":
            on_status("processing")

    opts = yt_dlp.parse_options(build_args(job["kind"], job["quality"], job)).ydl_opts
    opts.update(logger=YdlLogger(), progress_hooks=[progress_hook], postprocessor_hooks=[pp_hook],
                post_hooks=[lambda fn: state.update(final=fn)])
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(job["url"], download=True)
    path = state["final"]
    if not path:  # fall back to the info dict
        rd = (info or {}).get("requested_downloads") or [{}]
        path = rd[0].get("filepath") or (info or {}).get("filepath")
    if not path:
        raise RuntimeError("Download finished but no output file was reported")
    if not os.path.isabs(path):
        path = os.path.join(S.download_dir, path)
    return os.path.abspath(path)


# --------------------------------------------------------------------------- job store
class Store:
    def __init__(self, path):
        self.path, self.lock = path, threading.RLock()
        self.jobs, self.cancelled = {}, set()
        self.q, self.last_save = queue.Queue(), 0.0

    def load(self):
        try:
            with open(self.path) as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return
        for j in sorted(saved, key=lambda j: j.get("createdAt", 0)):
            for k in ("playlistId", "playlistTitle", "playlistIndex"):
                j.setdefault(k, None)
            if j.get("status") == "done":
                if not j.get("_path") or not os.path.isfile(os.path.join(S.download_dir, j["_path"])):
                    continue  # file is gone: drop
            elif j.get("status") in ACTIVE:
                j["status"], j["speed"], j["eta"] = "queued", None, None
            self.jobs[j["id"]] = j
            if j["status"] == "queued":
                self.q.put(j["id"])
        self.save()

    def save(self, force=True):
        with self.lock:
            now = time.time()
            if not force and now - self.last_save < 2:
                return
            self.last_save = now
            tmp = self.path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(list(self.jobs.values()), f)
            os.replace(tmp, self.path)

    def add(self, job):
        with self.lock:
            self.jobs[job["id"]] = job
            self.save()
        self.q.put(job["id"])

    def get(self, jid):
        with self.lock:
            j = self.jobs.get(jid)
            return dict(j) if j else None

    def all(self):
        with self.lock:
            return sorted((dict(j) for j in self.jobs.values()), key=lambda j: -j["createdAt"])

    def update(self, jid, **kw):
        with self.lock:
            j = self.jobs.get(jid)
            if not j:
                return
            if "progress" in kw:  # never go backwards
                kw["progress"] = max(j["progress"], min(1.0, float(kw["progress"])))
            status_changed = "status" in kw and kw["status"] != j["status"]
            j.update(kw)
            self.save(force=status_changed)

    def remove(self, jid):
        with self.lock:
            self.cancelled.add(jid)
            j = self.jobs.pop(jid, None)
            self.save()
            return j

    def find_dupe(self, key, kind, quality):
        """Existing job for the same video+kind+quality; a live one wins over a failed one."""
        failed = None
        for j in self.jobs.values():
            if (j["videoId"] or j["url"]) == key and j["kind"] == kind and j["quality"] == quality:
                if j["status"] != "error":
                    return dict(j)
                failed = failed or j
        return dict(failed) if failed else None


def public(job):
    return {k: v for k, v in job.items() if not k.startswith("_")}


def cleanup_partials(job):
    """Remove leftover .part/.ytdl/thumbnail files of a job (best effort)."""
    vid = job.get("videoId")
    if not vid:
        return
    sub = "Audio" if job["kind"] == "mp3" else "Videos"
    for p in glob.glob(os.path.join(glob.escape(S.download_dir), sub, "*", f"*[[]{vid}[]]*")):
        if re.search(r"\.(part|ytdl|temp)\b|\.(webp|jpg|png)$", p):
            try:
                os.remove(p)
            except OSError:
                pass


def delete_job_files(job):
    path = job.get("_path")
    if path and not any(j.get("_path") == path for j in STORE.jobs.values()):
        try:
            os.remove(os.path.join(S.download_dir, path))
        except OSError:
            pass
    cleanup_partials(job)


def tag_playlist_mp3(path, job):
    """Album / track / album-artist ID3 tags for playlist mp3s; never fails the job."""
    try:
        from mutagen.id3 import ID3, ID3NoHeaderError, TALB, TPE2, TRCK
        try:
            tags = ID3(path)
        except ID3NoHeaderError:
            tags = ID3()
        tags.setall("TALB", [TALB(encoding=3, text=[job["playlistTitle"] or "Playlist"])])
        tags.setall("TRCK", [TRCK(encoding=3, text=[f"{job['playlistIndex']}/{job.get('_plCount') or job['playlistIndex']}"])])
        if job.get("_plChannel"):
            tags.setall("TPE2", [TPE2(encoding=3, text=[job["_plChannel"]])])
        tags.save(path)
    except Exception as e:  # noqa: BLE001
        log.warning("tagging %s failed: %s", path, e)


def run_job(jid):
    if not (job := STORE.get(jid)) or job["status"] != "queued":
        return
    STORE.update(jid, status="downloading", error=None)

    def cancelled():
        return jid in STORE.cancelled

    def on_progress(frac, speed, eta):
        STORE.update(jid, progress=frac, speed=speed, eta=eta)

    def on_info(i):
        STORE.update(jid, **{k: v for k, v in i.items() if v})

    try:
        path = run_download(job, on_progress, lambda s: STORE.update(jid, status=s, speed=None, eta=None),
                            cancelled, on_info)
        if cancelled():
            raise JobCancelled()
        if job["kind"] == "mp3" and job.get("playlistId") and path.lower().endswith(".mp3"):
            tag_playlist_mp3(path, job)
        STORE.update(jid, status="done", progress=1.0, speed=None, eta=None, error=None,
                     filename=os.path.basename(path), size=os.path.getsize(path),
                     _path=os.path.relpath(path, S.download_dir), finishedAt=now_ms())
    except Exception as e:  # noqa: BLE001
        if cancelled():
            cleanup_partials(job)
            return
        log.warning("job %s failed: %s", jid, e)
        STORE.update(jid, status="error", error=clean_error(e), speed=None, eta=None)


def worker(store):
    while True:
        jid = store.q.get()
        if jid is None:
            return
        try:
            run_job(jid)
        except Exception:  # noqa: BLE001
            log.exception("worker crashed on job %s", jid)


def init(**cfg):
    """(Re)create state: configure, make dirs, load jobs, start workers. Returns the Store."""
    global STORE
    configure(**cfg)
    os.makedirs(S.download_dir, exist_ok=True)
    os.makedirs(S.data_dir, exist_ok=True)
    STORE = Store(os.path.join(S.data_dir, "jobs.json"))
    STORE.load()
    for _ in range(S.max_concurrent):
        threading.Thread(target=worker, args=(STORE,), daemon=True).start()
    return STORE


# --------------------------------------------------------------------------- HTTP
class ApiError(Exception):
    def __init__(self, status, msg, headers=None):
        super().__init__(msg)
        self.status, self.msg, self.headers = status, msg, headers or {}


def content_disposition(name, attach):
    ascii_name = re.sub(r'[^\x20-\x7e]|["\\%]', "_", name) or "download"
    return (f'{"attachment" if attach else "inline"}; filename="{ascii_name}"; '
            f"filename*=UTF-8''{urllib.parse.quote(name, safe='')}")


def parse_range(header, size):
    """Return (start, end) inclusive, None for 'serve whole file', or raise ApiError(416)."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", (header or "").strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None  # absent / multi-range / malformed: ignore, serve 200
    a, b = m.groups()
    if a:
        start, end = int(a), min(int(b) if b else size - 1, size - 1)
    else:  # suffix range: last n bytes
        n = int(b)
        start, end = max(size - n, 0), size - 1
        if n == 0:
            start = size
    if start >= size or start > end:
        raise ApiError(416, "Range not satisfiable", {"Content-Range": f"bytes */{size}"})
    return start, end


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "news-dl"

    # --- plumbing
    def log_message(self, *a):  # replaced by our own one-line log
        pass

    def send_response(self, code, message=None):
        self._status, self._started = code, True
        super().send_response(code, message)

    def end_headers(self):
        origin = (self.headers.get("Origin") if getattr(self, "headers", None) else None) or ""
        if origin and ("*" in S.origins or origin.rstrip("/") in S.origins):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Expose-Headers",
                             "Content-Length, Content-Range, Content-Disposition, Accept-Ranges")
        super().end_headers()

    def send_json(self, obj, status=200, headers=None):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 65536:
            raise ApiError(400, "Body too large")
        try:
            data = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise ApiError(400, "Invalid JSON")
        if not isinstance(data, dict):
            raise ApiError(400, "Expected a JSON object")
        return data

    def authed(self, qs):
        auth = self.headers.get("Authorization") or ""
        given = auth[7:].strip() if auth.lower().startswith("bearer ") else (qs.get("t") or [""])[0]
        return bool(S.token) and hmac.compare_digest(given.encode(), S.token.encode())

    def dispatch(self, method):
        self._status, self._started, self._path = 0, False, self.path.split("?")[0]
        try:
            self.route(method)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except ApiError as e:
            self.send_json({"error": e.msg}, e.status, e.headers)
        except Exception:  # noqa: BLE001
            log.exception("unhandled error")
            if self._started:
                self.close_connection = True
            else:
                self.send_json({"error": "Internal error"}, 500)
        finally:
            log.info("%s %s %s", method, self._path, self._status)

    do_GET = lambda self: self.dispatch("GET")        # noqa: E731
    do_HEAD = lambda self: self.dispatch("HEAD")      # noqa: E731
    do_POST = lambda self: self.dispatch("POST")      # noqa: E731
    do_DELETE = lambda self: self.dispatch("DELETE")  # noqa: E731
    do_OPTIONS = lambda self: self.dispatch("OPTIONS")  # noqa: E731

    # --- routing
    def route(self, method):
        u = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(u.query)
        if method == "OPTIONS":
            self.send_response(204)
            for k, v in (("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS, HEAD"),
                         ("Access-Control-Allow-Headers", "Authorization, Content-Type, Range"),
                         ("Access-Control-Allow-Private-Network", "true"),
                         ("Access-Control-Max-Age", "86400"), ("Content-Length", "0")):
                self.send_header(k, v)
            return self.end_headers()
        if not u.path.startswith("/api/"):
            raise ApiError(404, "Not found")
        if not self.authed(qs):
            raise ApiError(401, "Bad token")
        p, get = u.path[5:].rstrip("/"), method in ("GET", "HEAD")
        if get and p == "health":
            return self.send_json({"ok": True, "version": 1, "ytdlp": yt_dlp.version.__version__,
                                   "ffmpeg": bool(shutil.which("ffmpeg")), "deno": bool(shutil.which("deno"))})
        if get and p == "search":
            return self.search(qs)
        if p == "downloads":
            if method == "POST":
                return self.create_download()
            if get:
                return self.send_json({"jobs": [public(j) for j in STORE.all()]})
        if m := re.fullmatch(r"downloads/([0-9a-f]+)(/retry)?", p):
            job = STORE.get(m.group(1))
            if not job:
                raise ApiError(404, "Job not found")
            if m.group(2) and method == "POST":
                if job["status"] != "error":
                    raise ApiError(400, "Only failed downloads can be retried")
                return self.send_json({"job": public(self.requeue(job))})
            if not m.group(2) and get:
                return self.send_json({"job": public(job)})
            if not m.group(2) and method == "DELETE":
                STORE.remove(job["id"])  # sets the cancel flag; an active worker stops at its next hook
                delete_job_files(job)
                return self.send_json({"ok": True})
        if p == "playlists" and method == "POST":
            return self.create_playlist()
        if m := re.fullmatch(r"playlists/([A-Za-z0-9_-]+)(/retry)?", p):
            kind = (qs.get("kind") or [None])[0]
            if kind not in (None, "video", "mp3"):
                raise ApiError(400, "kind must be 'video' or 'mp3'")
            jobs = [j for j in STORE.all() if j.get("playlistId") == m.group(1) and kind in (None, j["kind"])]
            if m.group(2) and method == "POST":
                return self.send_json({"jobs": [public(self.requeue(j)) for j in jobs if j["status"] == "error"]})
            if not m.group(2) and method == "DELETE":
                for j in jobs:
                    STORE.remove(j["id"])
                    delete_job_files(j)
                return self.send_json({"ok": True, "removed": len(jobs)})
        if get and (m := re.fullmatch(r"files/([0-9a-f]+)", p)):
            return self.serve_file(m.group(1), qs)
        raise ApiError(404, "Not found")

    # --- handlers
    def search(self, qs):
        q = (qs.get("q") or [""])[0].strip()
        if not q:
            raise ApiError(400, "Missing q")
        try:
            n = max(1, min(25, int((qs.get("n") or ["12"])[0])))
        except ValueError:
            n = 12
        lid = list_id_from_url(q)
        if lid:  # playlist link (also watch?v=X&list=Y): expand it
            meta, items = self.get_playlist(q)
            return self.send_json({"items": items, "playlist": dict(meta, count=len(items))})
        with _search_lock:
            hit = _search_cache.get((q, n))
        if hit and time.time() - hit[0] < 600:
            return self.send_json({"items": hit[1], "playlist": None})
        try:
            items = call_with_timeout(run_search, 45, q, n)
        except TimeoutError:
            raise ApiError(500, "Search timed out")
        except Exception as e:  # noqa: BLE001
            raise ApiError(500, clean_error(e))
        with _search_lock:
            for k in [k for k, v in _search_cache.items() if time.time() - v[0] >= 600]:
                del _search_cache[k]
            _search_cache[(q, n)] = (time.time(), items)
        self.send_json({"items": items, "playlist": None})

    def get_playlist(self, url):
        """Cached (10 min) playlist expansion -> (meta, items); raises ApiError."""
        lid = list_id_from_url(url)
        with _search_lock:
            hit = _playlist_cache.get(lid)
        if hit and time.time() - hit[0] < 600:
            return hit[1], hit[2]
        try:
            meta, items = call_with_timeout(run_playlist, 120, url)
        except TimeoutError:
            raise ApiError(500, "Playlist lookup timed out")
        except Exception as e:  # noqa: BLE001
            raise ApiError(500, clean_error(e))
        items = items[:playlist_cap(lid)]
        meta = dict(meta, count=len(items))
        with _search_lock:
            for k in [k for k, v in _playlist_cache.items() if time.time() - v[0] >= 600]:
                del _playlist_cache[k]
            _playlist_cache[lid] = (time.time(), meta, items)
        return meta, items

    @staticmethod
    def kind_quality(b):
        kind = b.get("kind")
        if kind not in ("video", "mp3"):
            raise ApiError(400, "kind must be 'video' or 'mp3'")
        quality = str(b.get("quality") or "1080") if kind == "video" else "best"
        if quality not in ("best", "1080", "720", "480"):
            raise ApiError(400, "quality must be best, 1080, 720 or 480")
        return kind, quality

    @staticmethod
    def add_job(url, vid, kind, quality, title=None, channel=None, duration=None, thumb=None, pl=None):
        """Create + queue a job unless a live duplicate exists. Returns (job, created)."""
        with STORE.lock:
            dupe = STORE.find_dupe(vid or url, kind, quality)
            if dupe and dupe["status"] == "error":  # asking again retries it instead of duplicating it
                return Handler.requeue(dupe), True
            if dupe:
                return dupe, False
            pl = pl or {}
            job = {"id": secrets.token_hex(4), "url": url, "videoId": vid, "kind": kind, "quality": quality,
                   "status": "queued", "progress": 0.0, "speed": None, "eta": None,
                   "title": title or url, "channel": channel,
                   "duration": int(duration) if isinstance(duration, (int, float)) and not isinstance(duration, bool) else None,
                   "thumbnail": thumb or thumb_url(vid), "filename": None, "size": None, "error": None,
                   "createdAt": now_ms(), "finishedAt": None,
                   "playlistId": pl.get("id"), "playlistTitle": pl.get("title"), "playlistIndex": pl.get("index"),
                   "_plCount": pl.get("count"), "_plChannel": pl.get("channel"), "_path": None}
            STORE.add(job)
            return dict(job), True

    def create_download(self):
        b = self.read_json()
        url = b.get("url")
        if not isinstance(url, str) or not re.match(r"https?://\S+$", url.strip(), re.I):
            raise ApiError(400, "url must be an http(s) URL")
        kind, quality = self.kind_quality(b)
        url = url.strip()
        txt = lambda k: b[k].strip()[:300] if isinstance(b.get(k), str) and b[k].strip() else None  # noqa: E731
        thumb = b.get("thumbnail") if isinstance(b.get("thumbnail"), str) and b["thumbnail"].startswith("http") else None
        job, created = self.add_job(url, video_id_from_url(url), kind, quality, txt("title"), txt("channel"),
                                    b.get("duration"), thumb)
        self.send_json({"job": public(job)}, 201 if created else 200)

    def create_playlist(self):
        b = self.read_json()
        url = b.get("url")
        if not isinstance(url, str) or not re.match(r"https?://\S+$", url.strip(), re.I) \
                or not list_id_from_url(url.strip()):
            raise ApiError(400, "url must be an http(s) playlist URL (with list=)")
        kind, quality = self.kind_quality(b)
        meta, items = self.get_playlist(url.strip())
        pl = {"id": meta["id"], "title": meta["title"], "channel": meta.get("channel"), "count": len(items)}
        jobs, added = [], 0
        for i, it in enumerate(items, 1):
            job, created = self.add_job(it["url"], it["id"], kind, quality, it.get("title"), it.get("channel"),
                                        it.get("duration"), it.get("thumbnail"), dict(pl, index=i))
            added += created
            jobs.append(public(job))
        self.send_json({"playlist": {"id": pl["id"], "title": pl["title"], "count": pl["count"]},
                        "jobs": jobs, "added": added}, 201)

    @staticmethod
    def requeue(job):
        STORE.update(job["id"], status="queued", error=None, speed=None, eta=None, finishedAt=None)
        STORE.q.put(job["id"])
        return STORE.get(job["id"])

    def serve_file(self, jid, qs):
        job = STORE.get(jid)
        path = os.path.realpath(os.path.join(S.download_dir, job["_path"])) if job and job.get("_path") else None
        if not job or job["status"] != "done" or not path or not os.path.isfile(path) \
                or not path.startswith(os.path.realpath(S.download_dir) + os.sep):
            raise ApiError(404, "File not available")
        size, name = os.path.getsize(path), job["filename"] or os.path.basename(path)
        rng = parse_range(self.headers.get("Range"), size)
        start, end = rng if rng else (0, size - 1)
        ext = os.path.splitext(name)[1].lower()
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", MIME.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(max(0, end - start + 1)))
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Disposition", content_disposition(name, (qs.get("dl") or [""])[0] == "1"))
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(CHUNK, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def send_error(self, code, message=None, explain=None):  # malformed requests: keep the JSON contract
        try:
            self.send_json({"error": message or "Bad request"}, code)
        except OSError:
            pass


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    configure_from_env()
    if not S.token:
        sys.exit("ERROR: TOKEN is not set. Generate one with `openssl rand -hex 24` and put it in .env")
    init(token=S.token, port=S.port, download_dir=S.download_dir, data_dir=S.data_dir,
         allow_origin=",".join(S.origins), max_concurrent=S.max_concurrent, cookies_file=S.cookies_file,
         playlist_max=S.playlist_max)
    srv = ThreadingHTTPServer(("0.0.0.0", S.port), Handler)
    srv.daemon_threads = True
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown).start())
    log.info("news-dl listening on :%s (yt-dlp %s, downloads in %s)", S.port, yt_dlp.version.__version__, S.download_dir)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
