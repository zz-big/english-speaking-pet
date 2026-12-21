"""Fetching the models: cut short, from a second source, and never a wrong file."""
import hashlib
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from pet.core.ports import DownloadError
from pet.llm import download

WHOLE = bytes(range(256)) * 40


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.asked.append((self.path, self.headers.get("Range")))
        if self.path.startswith("/down"):
            return self.send_error(503)
        body = b"x" * len(WHOLE) if self.path.startswith("/wrong") else WHOLE
        start = int(self.headers["Range"][6:-1]) if self.headers.get("Range") else 0
        if start >= len(body):
            return self.send_error(416)
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(body) - start))
        self.end_headers()
        self.wfile.write(body[start:start + 1000] if self.path.startswith("/cut") else body[start:])

    def log_message(self, *_):
        pass


class Download(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Server)
        self.server.asked = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.folder = Path(tempfile.mkdtemp())
        self.target, self.part = self.folder / "m/a.gguf", self.folder / "m/a.gguf.part"
        digest = hashlib.sha256(WHOLE).hexdigest()
        files = [download.File(f"m/{name}.gguf", "r", "v", len(WHOLE), digest) for name in "abc"]
        patch = mock.patch.object(download, "FILES", files)
        patch.start()
        self.addCleanup(patch.stop)

    def files(self, *sources, wanted="a"):
        root = f"http://127.0.0.1:{self.server.server_port}"
        patch = mock.patch.object(download, "SOURCES", {k: f"{root}/{k}/{{name}}" for k in sources})
        patch.start()
        self.addCleanup(patch.stop)
        self.ready = mock.Mock()
        return download.ModelDownload(self.folder, {self.folder / f"m/{n}.gguf" for n in wanted}, self.ready)

    def test_the_next_source_goes_on_where_the_last_one_stopped(self):
        files = self.files("down", "cut", "good")
        self.assertEqual(files.missing(), len(WHOLE))
        self.assertEqual(list(files.fetch())[-1], (len(WHOLE), len(WHOLE)))
        self.assertEqual((self.target.read_bytes(), files.missing()), (WHOLE, 0))
        self.assertEqual(self.server.asked[-1], ("/good/a.gguf", "bytes=1000-"))
        self.ready.assert_called_once()

    def test_a_wrong_file_is_never_kept(self):
        with self.assertRaises(DownloadError):
            list(self.files("wrong").fetch())
        self.assertEqual(list(self.target.parent.iterdir()), [])
        self.ready.assert_not_called()
        list(self.files("wrong", "good").fetch())
        self.assertEqual(self.target.read_bytes(), WHOLE)

    def test_what_came_before_it_was_cut_short_is_kept(self):
        files = self.files("cut")
        with self.assertRaises(DownloadError):
            list(files.fetch())
        self.assertEqual(files.missing(), len(WHOLE) - 1000)

    def test_one_fetched_whole_but_not_yet_checked_is_not_fetched_again(self):
        self.part.parent.mkdir()
        self.part.write_bytes(WHOLE)
        list(self.files("good").fetch())
        self.assertEqual(self.target.read_bytes(), WHOLE)

    def test_only_what_the_app_runs_is_fetched_and_counted_together(self):
        self.target.parent.mkdir()
        self.target.write_bytes(WHOLE)
        files = self.files("good", wanted="ac")
        self.assertEqual(files.missing(), len(WHOLE))
        self.assertEqual(list(files.fetch())[-1], (2 * len(WHOLE), 2 * len(WHOLE)))
        self.assertEqual([path for path, _ in self.server.asked], ["/good/c.gguf"])
