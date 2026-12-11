"""Tests for app.py with yt-dlp calls replaced by fakes (no network)."""
import http.client
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.parse
from http.server import ThreadingHTTPServer

import app

TOKEN = "secret-token"
ORIGIN = "https://harrisn1229-code.github.io"
VID = "dQw4w9WgXcQ"
DATA = bytes(range(256)) * 12  # 3072 bytes


class FakeYdl:
    """Replacement for run_search / run_download."""
    def __init__(self):
        self.gate = threading.Event()
        self.gate.set()
        self.fail_urls = set()
        self.searches = 0
        self.playlists = 0

    def search(self, q, n):
        self.searches += 1
        return [{"id": VID, "title": f"Result for {q}", "channel": "Chan", "duration": 212,
                 "thumbnail": app.thumb_url(VID), "url": f"https://www.youtube.com/watch?v={VID}", "views": 5}]

    PL_IDS = ["aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"]

    def playlist(self, url):
        self.playlists += 1
        items = [{"id": v, "title": f"Song {i}", "channel": "Chan", "duration": 100 + i,
                  "thumbnail": app.thumb_url(v), "url": f"https://www.youtube.com/watch?v={v}", "views": None}
                 for i, v in enumerate(self.PL_IDS, 1)]
        return {"id": "PLtest123", "title": "My 100% Album: Live", "channel": "Artist",
                "url": "https://www.youtube.com/playlist?list=PLtest123"}, items

    def download(self, job, on_progress, on_status, is_cancelled, on_info=None):
        on_info and on_info({"title": "Real Title", "channel": "Real Chan", "duration": 212})
        on_progress(0.5, 1000.0, 3)
        deadline = time.time() + 5
        while not self.gate.is_set():
            if is_cancelled():
                raise app.JobCancelled()
            if time.time() > deadline:
                raise RuntimeError("gate timeout")
            time.sleep(0.01)
        if job["url"] in self.fail_urls:
            self.fail_urls.discard(job["url"])
            raise RuntimeError("ERROR: [youtube] boom: Video unavailable")
        on_status("processing")
        d = os.path.join(app.S.download_dir, "Videos", "Real Chan")
        os.makedirs(d, exist_ok=True)
        ext = "mp3" if job["kind"] == "mp3" else "mp4"
        if ext == "mp3":
            d = os.path.join(app.S.download_dir, "Audio", "Real Chan")
            os.makedirs(d, exist_ok=True)
        path = os.path.join(d, f"Réal \"Title\" [{job['videoId']}].{ext}")
        with open(path, "wb") as f:
            f.write(DATA)
        return path


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.fake = FakeYdl()
        cls._orig = (app.run_search, app.run_download, app.run_playlist)
        app.run_search, app.run_download = cls.fake.search, cls.fake.download
        app.run_playlist = cls.fake.playlist
        cls.store = app.init(token=TOKEN, download_dir=os.path.join(cls.tmp.name, "dl"),
                             data_dir=os.path.join(cls.tmp.name, "data"), allow_origin=ORIGIN)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.httpd.daemon_threads = True
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        for _ in range(app.S.max_concurrent):
            cls.store.q.put(None)
        app.run_search, app.run_download, app.run_playlist = cls._orig
        cls.tmp.cleanup()

    def setUp(self):
        self.fake.gate.set()
        app._playlist_cache.clear()
        for j in self.store.all():
            self.store.remove(j["id"])

    def req(self, method, path, body=None, headers=None, auth=True):
        h = dict(headers or {})
        if auth:
            h["Authorization"] = f"Bearer {TOKEN}"
        data = None
        if body is not None:
            data = json.dumps(body)
            h["Content-Type"] = "application/json"
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r, raw

    def jreq(self, *a, **kw):
        r, raw = self.req(*a, **kw)
        return r.status, json.loads(raw), r

    def wait_status(self, jid, status, timeout=5):
        end = time.time() + timeout
        while time.time() < end:
            j = self.jreq("GET", f"/api/downloads/{jid}")[1]["job"]
            if j["status"] == status:
                return j
            time.sleep(0.02)
        self.fail(f"job never reached {status}: {j}")

    def make_done(self, body=None):
        body = body or {"url": f"https://youtu.be/{VID}", "kind": "video"}
        s, d, _ = self.jreq("POST", "/api/downloads", body)
        return self.wait_status(d["job"]["id"], "done")


class TestAuthCors(Base):
    def test_auth(self):
        s, d, _ = self.jreq("GET", "/api/health", auth=False)
        self.assertEqual((s, d), (401, {"error": "Bad token"}))
        s, d, r = self.jreq("GET", "/api/health")
        self.assertEqual(s, 200)
        self.assertTrue(d["ok"] and d["version"] == 1 and "ytdlp" in d)
        self.assertEqual(self.jreq("GET", f"/api/health?t={TOKEN}", auth=False)[0], 200)
        self.assertEqual(self.jreq("GET", "/api/health?t=nope", auth=False)[0], 401)
        self.assertEqual(r.getheader("Content-Type"), "application/json")

    def test_cors(self):
        r, _ = self.req("OPTIONS", "/api/anything", headers={"Origin": ORIGIN}, auth=False)
        self.assertEqual(r.status, 204)
        self.assertEqual(r.getheader("Access-Control-Allow-Origin"), ORIGIN)
        self.assertEqual(r.getheader("Vary"), "Origin")
        self.assertIn("Range", r.getheader("Access-Control-Allow-Headers"))
        self.assertEqual(r.getheader("Access-Control-Allow-Private-Network"), "true")
        self.assertEqual(r.getheader("Access-Control-Max-Age"), "86400")
        self.assertIn("HEAD", r.getheader("Access-Control-Allow-Methods"))
        r, _ = self.req("GET", "/api/health", headers={"Origin": ORIGIN}, auth=False)  # 401 still has CORS
        self.assertEqual((r.status, r.getheader("Access-Control-Allow-Origin")), (401, ORIGIN))
        self.assertIn("Content-Range", r.getheader("Access-Control-Expose-Headers"))
        r, _ = self.req("OPTIONS", "/api/x", headers={"Origin": "https://evil.example"}, auth=False)
        self.assertIsNone(r.getheader("Access-Control-Allow-Origin"))


class TestSearch(Base):
    def test_search_shape_and_cache(self):
        s, d, _ = self.jreq("GET", "/api/search?q=hello+world&n=99")
        self.assertEqual(s, 200)
        item = d["items"][0]
        self.assertEqual(set(item), {"id", "title", "channel", "duration", "thumbnail", "url", "views"})
        before = self.fake.searches
        self.jreq("GET", "/api/search?q=hello+world&n=99")
        self.assertEqual(self.fake.searches, before)  # cached
        self.assertEqual(self.jreq("GET", "/api/search")[0], 400)

    def test_item_from_entry(self):
        self.assertIsNone(app.item_from_entry({"id": "UCchannelid_longer_than_11"}))
        it = app.item_from_entry({"id": VID, "title": "t", "uploader": "u", "duration": 3.0, "view_count": 7})
        self.assertEqual((it["channel"], it["duration"], it["views"]), ("u", 3, 7))

    def test_video_id(self):
        for u in (f"https://www.youtube.com/watch?v={VID}&t=3", f"https://youtu.be/{VID}",
                  f"https://www.youtube.com/shorts/{VID}", f"https://www.youtube.com/embed/{VID}",
                  f"https://music.youtube.com/watch?v={VID}"):
            self.assertEqual(app.video_id_from_url(u), VID, u)
        self.assertIsNone(app.video_id_from_url("https://example.com/watch?v=" + VID))


class TestDownloads(Base):
    def test_lifecycle_dedupe_retry_delete(self):
        self.fake.gate.clear()
        body = {"url": f"https://youtu.be/{VID}", "kind": "video", "title": "Hint", "duration": 10}
        s, d, _ = self.jreq("POST", "/api/downloads", body)
        self.assertEqual(s, 201)
        job = d["job"]
        self.assertEqual((job["videoId"], job["quality"], job["title"]), (VID, "1080", "Hint"))
        j = self.wait_status(job["id"], "downloading")
        time.sleep(0.1)
        j = self.jreq("GET", f"/api/downloads/{job['id']}")[1]["job"]
        self.assertEqual((j["progress"], j["title"]), (0.5, "Real Title"))
        s2, d2, _ = self.jreq("POST", "/api/downloads", body)  # dedupe
        self.assertEqual((s2, d2["job"]["id"]), (200, job["id"]))
        self.fake.gate.set()
        j = self.wait_status(job["id"], "done")
        self.assertEqual((j["progress"], j["size"], j["filename"].endswith(".mp4")), (1.0, len(DATA), True))
        self.assertEqual(len(self.jreq("GET", "/api/downloads")[1]["jobs"]), 1)
        path = os.path.join(app.S.download_dir, "Videos", "Real Chan", j["filename"])
        self.assertTrue(os.path.isfile(path))
        # persisted
        with open(os.path.join(app.S.data_dir, "jobs.json")) as f:
            saved = json.load(f)
        self.assertEqual(saved[0]["id"], job["id"])
        s, d, _ = self.jreq("DELETE", f"/api/downloads/{job['id']}")
        self.assertEqual((s, d), (200, {"ok": True}))
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.jreq("GET", f"/api/downloads/{job['id']}")[0], 404)

    def test_validation(self):
        self.assertEqual(self.jreq("POST", "/api/downloads", {"url": "ftp://x", "kind": "mp3"})[0], 400)
        self.assertEqual(self.jreq("POST", "/api/downloads", {"url": "https://x.y/a", "kind": "gif"})[0], 400)

    def test_error_and_retry(self):
        url = f"https://youtu.be/{VID}"
        self.fake.fail_urls.add(url)
        s, d, _ = self.jreq("POST", "/api/downloads", {"url": url, "kind": "mp3"})
        j = self.wait_status(d["job"]["id"], "error")
        self.assertEqual(j["error"], "[youtube] boom: Video unavailable")
        self.assertEqual(self.jreq("POST", f"/api/downloads/{j['id']}/retry")[0], 200)
        j = self.wait_status(j["id"], "done")
        self.assertEqual(self.jreq("POST", f"/api/downloads/{j['id']}/retry")[0], 400)  # not an error job

    def test_cancel_active(self):
        self.fake.gate.clear()
        s, d, _ = self.jreq("POST", "/api/downloads", {"url": f"https://youtu.be/{VID}", "kind": "video"})
        self.wait_status(d["job"]["id"], "downloading")
        self.assertEqual(self.jreq("DELETE", f"/api/downloads/{d['job']['id']}")[0], 200)
        time.sleep(0.2)
        self.assertEqual(self.jreq("GET", "/api/downloads")[1]["jobs"], [])


class TestFiles(Base):
    def setUp(self):
        super().setUp()
        self.job = self.make_done()
        self.url = f"/api/files/{self.job['id']}"

    def test_full_and_head(self):
        r, raw = self.req("GET", self.url)
        self.assertEqual((r.status, raw), (200, DATA))
        self.assertEqual(r.getheader("Accept-Ranges"), "bytes")
        self.assertEqual(r.getheader("Content-Type"), "video/mp4")
        self.assertTrue(r.getheader("Content-Disposition").startswith("inline; filename="))
        r, raw = self.req("HEAD", self.url)
        self.assertEqual((r.status, raw, r.getheader("Content-Length")), (200, b"", str(len(DATA))))
        r, _ = self.req("GET", f"{self.url}?t={TOKEN}", auth=False)
        self.assertEqual(r.status, 200)

    def test_ranges(self):
        n = len(DATA)
        for hdr, a, b in (("bytes=10-19", 10, 19), ("bytes=100-", 100, n - 1), ("bytes=-50", n - 50, n - 1),
                          ("bytes=0-999999", 0, n - 1)):
            r, raw = self.req("GET", self.url, headers={"Range": hdr})
            self.assertEqual(r.status, 206, hdr)
            self.assertEqual(r.getheader("Content-Range"), f"bytes {a}-{b}/{n}")
            self.assertEqual(r.getheader("Content-Length"), str(b - a + 1))
            self.assertEqual(raw, DATA[a:b + 1])
        r, _ = self.req("GET", self.url, headers={"Range": f"bytes={n}-"})
        self.assertEqual(r.status, 416)
        self.assertEqual(r.getheader("Content-Range"), f"bytes */{n}")

    def test_download_disposition(self):
        r, _ = self.req("GET", self.url + "&dl=1" if "?" in self.url else self.url + "?dl=1")
        cd = r.getheader("Content-Disposition")
        self.assertTrue(cd.startswith('attachment; filename="R_al _Title_ ['), cd)
        self.assertIn("filename*=UTF-8''R%C3%A9al%20%22Title%22%20%5B" + VID, cd)
        self.assertEqual(urllib.parse.unquote(cd.split("UTF-8''")[1]), self.job["filename"])

    def test_missing(self):
        self.assertEqual(self.jreq("GET", "/api/files/deadbeef")[0], 404)
        os.remove(os.path.join(app.S.download_dir, self.job["_path"] if "_path" in self.job else
                               os.path.join("Videos", "Real Chan", self.job["filename"])))
        self.assertEqual(self.jreq("GET", self.url)[0], 404)


class TestPlaylists(Base):
    PL = "https://www.youtube.com/playlist?list=PLtest123"

    def test_search_playlist(self):
        before = self.fake.playlists
        s, d, _ = self.jreq("GET", "/api/search?q=" + urllib.parse.quote(self.PL))
        self.assertEqual(s, 200)
        self.assertEqual([i["id"] for i in d["items"]], FakeYdl.PL_IDS)
        self.assertEqual(d["playlist"], {"id": "PLtest123", "title": "My 100% Album: Live", "channel": "Artist",
                                         "count": 3, "url": self.PL})
        self.jreq("GET", "/api/search?q=" + urllib.parse.quote(f"https://www.youtube.com/watch?v={VID}&list=PLtest123"))
        self.assertEqual(self.fake.playlists, before + 1)  # second lookup came from the cache
        self.assertIsNone(self.jreq("GET", "/api/search?q=plain")[1]["playlist"])

    def test_create_dedupe_retry_delete(self):
        self.assertEqual(self.jreq("POST", "/api/playlists", {"url": f"https://youtu.be/{VID}", "kind": "mp3"})[0], 400)
        self.fake.fail_urls.add("https://www.youtube.com/watch?v=bbbbbbbbbbb")
        s, d, _ = self.jreq("POST", "/api/playlists", {"url": self.PL, "kind": "mp3"})
        self.assertEqual(s, 201)
        self.assertEqual((d["added"], d["playlist"]), (3, {"id": "PLtest123", "title": "My 100% Album: Live", "count": 3}))
        self.assertEqual([(j["videoId"], j["playlistIndex"], j["playlistId"], j["playlistTitle"]) for j in d["jobs"]],
                         [(v, i, "PLtest123", "My 100% Album: Live") for i, v in enumerate(FakeYdl.PL_IDS, 1)])
        ids = [j["id"] for j in d["jobs"]]
        self.wait_status(ids[0], "done")
        self.wait_status(ids[2], "done")
        self.wait_status(ids[1], "error")
        # mp3 tags written
        from mutagen.id3 import ID3
        done = self.jreq("GET", f"/api/downloads/{ids[1 - 1]}")[1]["job"]
        tags = ID3(os.path.join(app.S.download_dir, "Audio", "Real Chan", done["filename"]))
        self.assertEqual((str(tags["TALB"]), str(tags["TRCK"]), str(tags["TPE2"])), ("My 100% Album: Live", "1/3", "Artist"))
        # re-adding reuses live jobs and retries the failed one in place (no duplicate)
        self.fake.fail_urls.add("https://www.youtube.com/watch?v=bbbbbbbbbbb")
        s, d2, _ = self.jreq("POST", "/api/playlists", {"url": self.PL, "kind": "mp3"})
        self.assertEqual((d2["added"], [j["id"] for j in d2["jobs"]]), (1, ids))
        self.wait_status(ids[1], "error")
        # retry only touches errored jobs
        s, d3, _ = self.jreq("POST", "/api/playlists/PLtest123/retry?kind=video")
        self.assertEqual(d3["jobs"], [])
        s, d3, _ = self.jreq("POST", "/api/playlists/PLtest123/retry?kind=mp3")
        self.assertEqual([j["id"] for j in d3["jobs"]], [ids[1]])
        self.wait_status(ids[1], "done")
        # delete by kind removes jobs and files
        s, d4, _ = self.jreq("DELETE", "/api/playlists/PLtest123?kind=video")
        self.assertEqual(d4, {"ok": True, "removed": 0})
        time.sleep(0.2)
        s, d4, _ = self.jreq("DELETE", "/api/playlists/PLtest123")
        self.assertEqual((s, d4["removed"]), (200, 3))  # no duplicate job for the retried track
        self.assertEqual(self.jreq("GET", "/api/downloads")[1]["jobs"], [])

    def test_old_jobs_have_null_playlist_fields(self):
        j = self.make_done()
        self.assertEqual((j["playlistId"], j["playlistTitle"], j["playlistIndex"]), (None, None, None))

    def test_template_and_helpers(self):
        job = {"playlistId": "P", "playlistTitle": "My 100% Album: Live/x", "playlistIndex": 7, "_plCount": 12}
        o = app.yt_dlp.parse_options(app.build_args("mp3", "best", job)).ydl_opts
        self.assertEqual(o["outtmpl"]["default"], "Audio/My 100%% Album： Live⧸x/07 - %(title).150B [%(id)s].%(ext)s")
        job["_plCount"] = 150
        o = app.yt_dlp.parse_options(app.build_args("video", "720", job)).ydl_opts
        self.assertTrue(o["outtmpl"]["default"].startswith("Videos/My 100%% Album： Live⧸x/007 - "))
        self.assertEqual(app.list_id_from_url("https://music.youtube.com/playlist?list=OLAK5uy_x"), "OLAK5uy_x")
        self.assertIsNone(app.list_id_from_url(f"https://youtu.be/{VID}"))
        self.assertEqual(app.playlist_cap("RDabc"), 50)
        self.assertEqual(app.playlist_cap("PLabc"), app.S.playlist_max)


class TestRestart(unittest.TestCase):
    def test_reload_drops_missing_and_requeues(self):
        with tempfile.TemporaryDirectory() as t:
            dl, data = os.path.join(t, "dl"), os.path.join(t, "data")
            os.makedirs(data)
            base = {"url": "https://x.y", "videoId": None, "kind": "mp3", "quality": "best", "progress": 0.4,
                    "speed": 1, "eta": 1, "title": "t", "channel": None, "duration": None, "thumbnail": None,
                    "filename": None, "size": None, "error": None, "createdAt": 1, "finishedAt": None, "_path": None}
            jobs = [dict(base, id="aa", status="downloading"), dict(base, id="bb", status="done", _path="gone.mp3")]
            with open(os.path.join(data, "jobs.json"), "w") as f:
                json.dump(jobs, f)
            app.configure(token="x", download_dir=dl, data_dir=data)
            os.makedirs(dl)
            s = app.Store(os.path.join(data, "jobs.json"))
            s.load()
            self.assertEqual(list(s.jobs), ["aa"])
            self.assertEqual(s.jobs["aa"]["status"], "queued")


if __name__ == "__main__":
    unittest.main()
