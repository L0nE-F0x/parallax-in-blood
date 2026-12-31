"""Preview one trusted Parallax folder export on 127.0.0.1. No project code is executed."""
import argparse
from contextlib import ExitStack
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import stat
import sys
from threading import Thread
import webbrowser

MANIFEST = "parallax-web.json"
# 48 MiB of models, 256 MiB of sounds, and the player.
BUDGET = 320 << 20
ASSET = re.compile(r"assets/([0-9a-f]{64})\.(js|css|json|wasm|woff2|woff|ttf|otf|glb|svg|png|jpg|mp3|wav|bin)")
MODULE = re.compile(r"runtime/([0-9a-f]{20})/([a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+\.js)")
MIME = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
        "json": "application/json", "js": "text/javascript", "wasm": "application/wasm",
        "woff2": "font/woff2", "woff": "font/woff", "ttf": "font/ttf", "otf": "font/otf", "svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg", "glb": "model/gltf-binary", "mp3": "audio/mpeg", "wav": "audio/wav",
        "bin": "application/octet-stream"}


def check(valid, message):
    if not valid:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    check(len(obj) == len(pairs), "Duplicate manifest key")
    return obj


def read(path, limit):
    """Walk every component without following links, including the export root."""
    with ExitStack() as stack:
        parent = None
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        for part in path.parent.parts:
            parent = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
            stack.callback(os.close, parent)
        fd = os.open(path.name, flags, dir_fd=parent)
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(fd)
            check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit,
                  f"Expected a single regular file within the size limit for {path.name}")
            data = handle.read(info.st_size + 1)
            check(len(data) == info.st_size, f"File changed while reading {path.name}")
            return data


def check_scene(files, scene, expected=None):
    # A valid per-file digest cannot reveal a missing manifest entry. Check
    # the typed resource fields before a browser can request any game data.
    data = json.loads(files[scene].decode("utf8"), object_pairs_hook=unique)
    check(isinstance(data, dict), "Invalid web scene")

    # A campaign of guest games. A game with mode play has its levels in one scene.
    if "levels" in data and data.get("mode") != "play":
        levels = data["levels"]
        check(expected is None and set(data) == {"levels"} and isinstance(levels, list)
              and 2 <= len(levels) <= 12, "Invalid campaign or nested level")
        for level in levels:
            check(isinstance(level, dict) and set(level) == {"title", "scene", "sizes"}
                  and isinstance(level["title"], str) and isinstance(level["sizes"], dict),
                  "Invalid level descriptor")
            name = level["scene"]
            check(isinstance(name, str) and name in files and name.endswith(".json")
                  and len(files[name]) <= 128 << 10, "Missing or oversized level scene")
            check_scene(files, name, level["sizes"])
        return

    used = {scene}

    def resource(name, extension):
        check(isinstance(name, str) and name in files and name.endswith("." + extension),
              f"Missing or invalid {extension} scene resource")
        used.add(name)

    for key, ext in (("wasm", "wasm"), ("payload", "bin"), ("hero", "glb"), ("companion", "glb"), ("music", "mp3")):
        if key in data:
            resource(data[key], ext)
    check(data.get("mode") != "play" or {"wasm", "payload"} <= data.keys(), "Missing game rules or level data")
    assets = data.get("assets", [])
    check(isinstance(assets, list), "Invalid scene asset list")
    for item in assets:
        check(isinstance(item, dict), "Invalid scene asset")
        if "uri" in item:
            resource(item["uri"], "bin" if isinstance(item["uri"], str) and item["uri"].endswith(".bin") else "glb")
            pictures = item.get("sharp", [])
            check(isinstance(pictures, list), "Invalid pictures of a model")
            for row in pictures:
                check(isinstance(row, dict) and type(row.get("image")) is int, "Invalid picture of a model")
                resource(row.get("uri"), "png" if str(row.get("uri")).endswith(".png") else "jpg")
    heard = data.get("sounds", [])
    check(isinstance(heard, list), "Invalid sound list")
    for item in heard:
        ext = {"audio/wav": "wav", "audio/mpeg": "mp3"}.get(item.get("type")) if isinstance(item, dict) else None
        check(ext, "Invalid sound")
        resource(item.get("uri"), ext)
    if expected is not None:
        check(data.get("mode") in ("custom", "vale") and "wasm" in data and
              (data["mode"] != "vale" or "hero" in data), "Invalid campaign game")
        check(expected.keys() == used and all(type(n) is int and len(files[path]) == n
              for path, n in expected.items()) and sum(expected.values()) <= 65 << 20,
              "Level resource inventory mismatch or level exceeds 65 MiB")


def snapshot(directory):
    """Verify once and serve these exact bytes, even if the folder later changes."""
    check(os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"),
          "This preview server needs directory-relative opens and O_NOFOLLOW")
    root = Path(directory).absolute()
    raw = read(root / MANIFEST, 128 << 10)
    doc = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    check(isinstance(doc, dict) and set(doc) == {"schema", "entry", "scene", "files"} and
          type(doc["schema"]) is int and doc["schema"] == 1 and doc["entry"] == "index.html",
          "Expected a Parallax web folder manifest, schema 1")
    files, scene = doc["files"], doc["scene"]
    check(isinstance(files, dict) and 0 < len(files) <= 512 and "index.html" in files and
          isinstance(scene, str) and scene in files and scene.endswith(".json"), "Invalid web file list")
    verified = {MANIFEST: raw}
    remaining = BUDGET
    modules = {}
    tags = set()
    for name, item in files.items():
        asset, module = ASSET.fullmatch(name), MODULE.fullmatch(name)
        check(asset or module or name == "index.html", "Invalid export filename")
        check(isinstance(item, dict) and set(item) == {"size", "sha256"} and
              type(item["size"]) is int and 0 < item["size"] <= remaining,
              f"Invalid size or preview exceeds {BUDGET >> 20} MiB at {name}")
        data = read(root / name, item["size"])
        digest = hashlib.sha256(data)
        check(len(data) == item["size"] and digest.hexdigest() == item["sha256"],
              f"Size or digest mismatch for {name}")
        if asset:
            check(asset[1] == digest.hexdigest(), f"Content address mismatch for {name}")
        if module:
            tags.add(module[1])
            modules[module[2]] = digest.digest()
        verified[name] = data
        remaining -= len(data)
    # Folder.finish gives the entire import graph one content address.
    tag = hashlib.sha256(b"".join(k.encode() + b"\0" + v for k, v in sorted(modules.items())))
    check(tags == {tag.hexdigest()[:20]}, "Runtime module digest mismatch")
    check_scene(verified, scene)
    return verified


class Preview(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET(head=True)

    def do_GET(self, head=False):
        if self.headers.get_all("Host") != [self.server.authority]:
            self.send_error(421)
            return
        # Match the original request target literally. Never translate a URL
        # into a filesystem path or allow a second leading slash.
        target = self.requestline.split()[1].partition("?")[0]
        name = "index.html" if target == "/" else target[1:]
        data = self.server.files.get(name)
        if not target.startswith("/") or data is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", MIME[name.rsplit(".", 1)[1]])
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache" if name in ("index.html", MANIFEST)
                         else "public, max-age=31536000, immutable")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        if not head:
            self.wfile.write(data)


def server(directory, port=0):
    check(0 <= port <= 65535, "Choose a port between 0 and 65535")
    files = snapshot(directory)
    http = ThreadingHTTPServer(("127.0.0.1", port), Preview)
    http.authority = f"127.0.0.1:{http.server_port}"
    http.files = files
    return http


def open_browser(url):
    try:
        if webbrowser.open(url):
            return
    except (OSError, webbrowser.Error):
        pass
    print("Open the URL above in a browser.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--port", type=int, default=0, help="Local port, default 0 selects a free port")
    parser.add_argument("--open", action="store_true", help="Open the verified local URL in your browser")
    args = parser.parse_args()
    try:
        with server(args.directory, args.port) as http:
            url = "http://" + http.authority + "/"
            print(url, flush=True)
            if args.open:
                # Some launchers block until the browser exits. The HTTP
                # loop must be able to answer their first request immediately.
                Thread(target=open_browser, args=(url,), daemon=True).start()
            http.serve_forever()
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, RecursionError) as error:
        print("Parallax preview failed.", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
