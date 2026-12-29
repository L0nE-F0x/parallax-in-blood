"""Exercise real Folder.finish exports on one ephemeral local port."""
import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event, Thread
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import web_package
import web_serve


@unittest.skipUnless(os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"), "POSIX file descriptors")
class TestPreview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Parallax web ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "Export"
        build = web_package.Folder(self.root)
        self.wasm = build.asset("wasm", b"\0asm\1\0\0\0")
        self.css = build.asset("css", b"body{}")
        self.model = build.asset("glb", b"sample")
        self.music = build.asset("mp3", b"fixture")
        build.finish("<!doctype html>RUN", "RUN", json.dumps({
            "wasm": self.wasm, "assets": [{"uri": self.model}, {"slot": 1}], "music": self.music,
        }), {
            "gallery/main.js": b'import {run} from "../engine/run.js";run()',
            "engine/run.js": b"export function run(){}",
        }, "gallery/main.js")
        self.script = next(name for name in build.files if name.startswith("runtime/"))
        self.manifest = self.root / "parallax-web.json"

    def start(self):
        server = web_serve.server(self.root)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        self.addCleanup(server.server_close)
        task = Thread(target=server.serve_forever, args=(.01,), daemon=True)
        task.start()
        self.addCleanup(task.join, 2)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def get(self, url, method="GET", hosts=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.putrequest(method, url, skip_host=hosts is not None)
            for name in hosts or ():
                conn.putheader("Host", name)
            conn.endheaders()
            reply = conn.getresponse()
            return reply.status, reply.headers, reply.read()
        finally:
            conn.close()

    def test_verified_content_headers_and_snapshot(self):
        saved = (self.root / "index.html").read_bytes()
        self.start()
        (self.root / "index.html").write_bytes(b"edited after startup")
        for name in ["/", "/index.html", "/?backend=webgpu"]:
            status, headers, data = self.get(name)
            self.assertEqual((status, data), (200, saved))
            self.assertEqual(headers["Cache-Control"], "no-cache")
            self.assertEqual(headers.get_content_type(), "text/html")
        for name, mime in [(self.script, "text/javascript"), (self.css, "text/css"), (self.wasm, "application/wasm")]:
            status, headers, data = self.get("/" + name)
            self.assertEqual((status, data), (200, (self.root / name).read_bytes()))
            self.assertEqual(headers.get_content_type(), mime)
            self.assertIn("immutable", headers["Cache-Control"])
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        status, headers, data = self.get("/parallax-web.json", "HEAD")
        self.assertEqual((status, data), (200, b""))
        self.assertEqual(int(headers["Content-Length"]), self.manifest.stat().st_size)
        self.assertEqual(headers["Cache-Control"], "no-cache")

    def test_host_and_url(self):
        (self.root / "extra").write_bytes(b"unlisted")
        self.start()
        expected = f"127.0.0.1:{self.port}"
        for hosts in [[], [expected, expected], ["localhost.fake"], ["127.0.0.1:1"]]:
            self.assertEqual(self.get("/", hosts=hosts)[0], 421)
        for url in ["/extra", "/assets/", "/../index.html", "//index.html", "/%2e%2e/index.html",
                    "/assets%2fextra", "/./index.html", "/%69ndex.html"]:
            self.assertEqual(self.get(url)[0], 404, url)
        self.assertEqual(self.get("/", "POST")[0], 501)

    def test_manifest_rejects_outside_names_sizes_and_bad_hashes(self):
        original = self.manifest.read_text()
        for field, value in [("size", 1), ("size", True), ("size", 1 << 32), ("sha256", "0" * 64)]:
            doc = json.loads(original)
            doc["files"][self.wasm][field] = value
            self.manifest.write_text(json.dumps(doc))
            with self.assertRaises(ValueError):
                web_serve.snapshot(self.root)
        for name in ["../secret", "/etc/fake", "runtime/x/.hidden", "assets/../file", "extra"]:
            doc = json.loads(original)
            doc["files"][name] = doc["files"].pop(self.wasm)
            self.manifest.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "Invalid export filename"):
                web_serve.snapshot(self.root)
        self.manifest.write_text(original.replace('"schema": 1', '"schema": 1, "schema": 1'))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            web_serve.snapshot(self.root)

    def test_content_addresses(self):
        for name in (self.wasm, self.script):
            data = (self.root / name).read_bytes()
            altered = b"!" + data[1:]
            doc = json.loads(self.manifest.read_text())
            doc["files"][name]["sha256"] = hashlib.sha256(altered).hexdigest()
            (self.root / name).write_bytes(altered)
            saved = self.manifest.read_bytes()
            self.manifest.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "address mismatch|module digest"):
                web_serve.snapshot(self.root)
            (self.root / name).write_bytes(data)
            self.manifest.write_bytes(saved)

    def test_manifest_cannot_omit_referenced_assets(self):
        original = self.manifest.read_text()
        for name in (self.wasm, self.model, self.music):
            doc = json.loads(original)
            del doc["files"][name]
            self.manifest.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "scene resource"):
                web_serve.snapshot(self.root)

    def test_blocking_opener_receives_first_page(self):
        # Exercise the actual --open path without ever starting a browser.
        http = web_serve.server(self.root)
        self.port = http.server_port
        done, results = Event(), []

        def browser(url):
            try:
                results.append((url, self.get("/")[0]))
                return True
            finally:
                done.set()

        with patch.object(web_serve, "server", return_value=http), \
             patch.object(web_serve.webbrowser, "open", side_effect=browser), \
             patch.object(sys, "argv", ["web_serve.py", str(self.root), "--open"]):
            worker = Thread(target=web_serve.main, daemon=True)
            worker.start()
            try:
                self.assertTrue(done.wait(5), "Browser opener stalled HTTP startup")
                self.assertEqual(results, [(f"http://127.0.0.1:{self.port}/", 200)])
            finally:
                http.shutdown()
                worker.join(2)
            self.assertFalse(worker.is_alive())

    def test_links(self):
        for item in [self.manifest, self.root / self.wasm, self.root / "runtime", self.root]:
            other = self.root.parent / "outside"
            item.rename(other)
            item.symlink_to(other)
            with self.assertRaises((ValueError, OSError)):
                web_serve.snapshot(self.root)
            item.unlink()
            other.rename(item)
        os.link(self.root / "index.html", self.root.parent / "linked")
        with self.assertRaises(ValueError):
            web_serve.snapshot(self.root)

    def test_cli(self):
        cmd = [sys.executable, "-I", "-B", Path(web_serve.__file__), self.root, "--port"]
        fail = subprocess.run([*cmd, "70000"], capture_output=True, timeout=4)
        self.assertNotEqual(fail.returncode, 0)
        with subprocess.Popen([*cmd, "0"], stdout=subprocess.PIPE, text=True) as process:
            try:
                url = process.stdout.readline().strip()
                self.assertRegex(url, r"^http://127\.0\.0\.1:[1-9][0-9]*/$")
                self.port = int(url.split(":")[-1][:-1])
                self.assertEqual(self.get("/")[0], 200)
            finally:
                process.terminate()
                process.wait(timeout=4)


if __name__ == "__main__":
    unittest.main()
