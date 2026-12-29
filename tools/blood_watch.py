#!/usr/bin/env python3
"""Compare the pinned Blood version with the official releases.

Reads the pin from workspace.blood and the public release list from GitHub.
Prints what a newer release changes for this engine and where the pin is
written. It downloads no compiler and changes no file.

  python3 -I -B tools/blood_watch.py            notes that matter to us
  python3 -I -B tools/blood_watch.py --all      every note
  python3 -I -B tools/blood_watch.py --json     the same for an agent

Exit code: 0 the pin is the newest release, 1 there is a newer one, 2 error.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
HOST = "api.github.com"
RELEASES = f"https://{HOST}/repos/anomalyco/blood/releases?per_page=50"
LIMIT = 8 * 1024 * 1024
# What this engine leans on. A note that names one of these is worth reading.
AREAS = (
    ("C calls", r"\bffi\b|extern service|@indirect|@c_fn|@repr|cdylib|c[-_ ]source|\blink(?:er|ing)?\b|\babi\b"),
    ("Wasm", r"wasm"),
    ("speed", r"\bsimd\b|thinlto|\blto\b|\bllvm\b|performance|slowdown|speed|faster|codegen|inlin"),
    ("ownership", r"ownership|borrow|view_escapes|\bmoved?\b|\bloans?\b"),
    ("safety", r"\basan\b|sanitizer|miscompil|unsound|memory leak|use[- ]after|overflow|security|\bcve\b"),
    ("compiler", r"blood (?:check|build|test|fmt|lint)|cold[- ]check|\bquery\b|\bcache\b|capabilit|\bcaps\b"),
    ("std", r"std\.(?:sys|os|mem|ffi|text|num|json|slice|math|f32|f64|tasks|path)|\bvec\b"),
    ("packages", r"pkg/(?:mcp|jsonrpc|image|json|http)\b"),
    ("platforms", r"macos|windows|linux|arm64|aarch64"),
)
# A heading with one of these words is shown whole.
ALWAYS = re.compile(r"breaking|upgrade|migrat|security|deprecat|removed", re.I)
SKIP = {".git", "bin", "node_modules", "target", "__pycache__", "dist"}


class WatchError(Exception):
    pass


def version(text):
    """(1, 2, 3) for "v1.2.3", or None for anything that is not a plain release."""
    found = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", text or "")
    return tuple(map(int, found.groups())) if found else None


def clean(text):
    """Release text is someone else's: keep control codes away from the terminal."""
    return "".join(c for c in text if c in "\n\t" or (c.isprintable() and c != "\x7f"))


def pinned(root):
    try:
        text = (root / "workspace.blood").read_text(encoding="utf-8")
    except OSError as error:
        raise WatchError(f"Cannot read workspace.blood: {error.strerror}") from None
    found = re.search(r'^\s*toolchain:\s*"([^"]+)"', text, re.M)
    if not found or not version(found[1]):
        raise WatchError('workspace.blood has no toolchain: "X.Y.Z" line.')
    return found[1]


def pin_places(root, pin):
    """Code and build files that name the pin, as path:line. Documents are left out."""
    word = re.compile(r"(?<![\d.])" + re.escape(pin) + r"(?!\d|\.\d)")
    places = []
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if SKIP & set(parts) or path.is_symlink() or not path.is_file():
            continue
        if path.name != "Makefile" and path.suffix not in {".blood", ".py", ".h", ".c", ".sh", ".js", ".mjs", ".json"}:
            continue
        if path.stat().st_size > 2_000_000:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if word.search(line):
                places.append(f"{'/'.join(parts)}:{number}")
    return places


class SameHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, url):
        if not url.startswith(f"https://{HOST}/"):
            raise WatchError("The release list redirected to another host.")
        return super().redirect_request(request, fp, code, message, headers, url)


def fetch(timeout=20):
    # A fixed client name and no token: the request says nothing about its user.
    request = urllib.request.Request(RELEASES, headers={
        "User-Agent": "blood-watch", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.build_opener(SameHost).open(request, timeout=timeout) as reply:
            data = reply.read(LIMIT + 1)
    except urllib.error.HTTPError as error:
        hint = " GitHub limits anonymous requests; try again in an hour." if error.code in (403, 429) else ""
        raise WatchError(f"GitHub answered {error.code}.{hint}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise WatchError(f"Cannot reach GitHub: {getattr(error, 'reason', error)}") from None
    if len(data) > LIMIT:
        raise WatchError("The release list is too large.")
    return data


def read_releases(data):
    try:
        rows = json.loads(data)
    except ValueError:
        raise WatchError("The release list is not JSON.") from None
    if not isinstance(rows, list):
        raise WatchError("The release list has an unexpected shape.")
    out = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("draft") or row.get("prerelease"):
            continue
        number = version(row.get("tag_name") if isinstance(row.get("tag_name"), str) else "")
        if not number:
            continue
        files = {}
        for asset in row.get("assets") or []:
            name, digest = asset.get("name"), asset.get("digest")
            if isinstance(name, str) and re.fullmatch(r"[\w.+-]{1,120}", name) and name.startswith("blood-"):
                good = isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                files[name] = digest[7:] if good else None
        body = row.get("body")
        out[number] = {
            "version": ".".join(map(str, number)),
            "published": clean(str(row.get("published_at") or ""))[:10],
            "notes": clean(body) if isinstance(body, str) else "",
            "files": files,
        }
    if not out:
        raise WatchError("The list has no stable release.")
    return out


def sort_notes(body):
    """Split Markdown notes into (heading, text, areas) entries, code blocks joined."""
    entries, heading, fenced = [], "", False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        text = line.strip()
        if not text or re.fullmatch(r"<.*>|-{3,}|\*{3,}", text):
            continue
        if not fenced and text.startswith("#"):
            heading = text.lstrip("# ").strip()
            continue
        if heading.lower() == "assets":
            continue  # The files and their checksums come from the API.
        # A wrapped line or a nested bullet belongs to the entry above it.
        joins = entries and entries[-1][0] == heading and (
            fenced or (line[:1] in " \t" and not ALWAYS.search(heading)))
        if joins:
            entries[-1][1] += " / " + text if fenced else " " + text
        else:
            entries.append([heading, re.sub(r"^[-*+>]\s+", "", text), []])
    for entry in entries:
        entry[2] = [name for name, words in AREAS if re.search(words, entry[1], re.I)]
    return entries


def compare(root, releases):
    pin = pinned(root)
    newest = max(releases)
    newer = []
    for number in sorted(n for n in releases if n > version(pin)):
        release = releases[number]
        entries = sort_notes(release["notes"])
        notes = [dict(section=h, text=t, areas=a, must_read=bool(ALWAYS.search(h))) for h, t, a in entries]
        newer.append({**{k: release[k] for k in ("version", "published", "files")}, "notes": notes})
    return {
        "pinned": pin,
        "pin_is_published": version(pin) in releases,
        "latest": releases[newest]["version"],
        "newer": newer,
        "places": pin_places(root, pin) if newer else [],
    }


def show(result, everything):
    print(f"Pinned Blood {result['pinned']}, newest official release {result['latest']}.")
    if not result["newer"]:
        print("Nothing to do.")
        return
    for release in result["newer"]:
        print(f"\nBlood {release['version']}   {release['published']}")
        hidden, section = 0, None
        for note in release["notes"]:
            if not (everything or note["areas"] or note["must_read"]):
                hidden += 1
                continue
            if note["section"] != section:
                section = note["section"]
                print(f"  {section or 'Summary'}")
            label = f"[{', '.join(note['areas'])}] " if note["areas"] else ""
            print(f"    - {label}{note['text'][:600]}")
        if hidden:
            print(f"  {hidden} other note{'s' if hidden > 1 else ''} (--all shows them)")
        for name, digest in sorted(release["files"].items()):
            print(f"  {digest or 'no checksum listed':64}  {name}")
    print("\nThe pin is written in:")
    for place in result["places"]:
        print(f"  {place}")
    print("\nSaved projects carry the version they were made with. Keep accepting the old one.\n"
          "Nothing was changed. BLOOD.md lists the upgrade steps.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--all", action="store_true", help="show every release note")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    parser.add_argument("--releases", type=Path, metavar="FILE", help="read a saved release list, no network")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if args.releases:
            try:
                data = args.releases.read_bytes()
            except OSError as error:
                raise WatchError(f"Cannot read {args.releases}: {error.strerror}") from None
        else:
            data = fetch()
        result = compare(args.root, read_releases(data))
    except WatchError as error:
        print(f"blood_watch: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=1, ensure_ascii=False))
    else:
        show(result, args.all)
    return 1 if result["newer"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
