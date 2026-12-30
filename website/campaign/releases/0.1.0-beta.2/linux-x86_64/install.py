"""Pinned release verification and staging. No installation or client access."""

import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import urllib.parse
import urllib.request
import zlib


_RELEASE_ARCHIVE_LIMIT = 512 << 20
_RELEASE_EXPANDED_LIMIT = 1024 << 20
_RELEASE_MEMBER_LIMIT = 256 << 20
_RELEASE_ENTRY_LIMIT = 16384
_RELEASE_LAUNCHERS = {"start", "Parallax", "parallax/start"}
_RELEASE_DIGEST = re.compile(r"[0-9a-f]{64}")


def _release_origin(url):
    if not isinstance(url, str) or "\\" in url or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise ValueError("Use a complete HTTPS release address.")
    parts = urllib.parse.urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.fragment or parts.port == 0):
        raise ValueError("Use an HTTPS release address without credentials or fragments.")
    return parts.hostname, parts.port or 443


class _ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _release_origin(req.full_url) != _release_origin(newurl):
            raise ValueError("The release redirected to another origin.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _release_stream(source, name):
    if isinstance(source, Path):
        if not stat.S_ISDIR(source.lstat().st_mode):
            raise ValueError("Use the release directory itself.")
        fd = os.open(source / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise ValueError(f"Expected a regular file for {name}.")
        return os.fdopen(fd, "rb")
    origin = _release_origin(source)
    if urllib.parse.urlsplit(source).query:
        raise ValueError("Use the release directory URL without a query.")
    url = source.rstrip("/") + "/" + name
    response = urllib.request.build_opener(_ReleaseRedirect()).open(url, timeout=30)
    try:
        if response.status != 200 or _release_origin(response.geturl()) != origin:
            raise ValueError(f"Unexpected release response for {name}.")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise ValueError(f"Expected original release bytes for {name}.")
        return response
    except Exception:
        response.close()
        raise


def _release_transfer(reader, target, limit):
    digest = hashlib.sha256()
    count = 0
    with target.open("xb") as out:
        while True:
            chunk = reader.read(min(1 << 20, limit - count + 1))
            if not chunk:
                return count, digest.hexdigest()
            count += len(chunk)
            if count > limit:
                raise ValueError(f"{target.name} exceeds the release size limit.")
            digest.update(chunk)
            out.write(chunk)


def _release_manifest(raw):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("Duplicate release fields.")
        return dict(pairs)

    info = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if (not isinstance(info, dict)
            or set(info) != {"schema", "version", "platform", "archive", "bytes", "sha256"}
            or type(info["schema"]) is not int or info["schema"] != 1
            or not isinstance(info["version"], str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}", info["version"])
            or info["platform"] != "linux-x86_64" or info["archive"] != "Parallax.tar.gz"
            or type(info["bytes"]) is not int or not 0 < info["bytes"] <= _RELEASE_ARCHIVE_LIMIT
            or not isinstance(info["sha256"], str) or not _RELEASE_DIGEST.fullmatch(info["sha256"])):
        raise ValueError("Expected a Parallax Linux x86-64 release manifest.")
    return info


def _release_verify_key(pem, work):
    pem_lines = pem.strip().splitlines()
    if (len(pem_lines) < 3 or pem_lines[0] != b"-----BEGIN PUBLIC KEY-----"
            or pem_lines[-1] != b"-----END PUBLIC KEY-----"):
        raise ValueError("Provide the trusted Ed25519 public key in PEM format.")
    der = base64.b64decode(b"".join(pem_lines[1:-1]), validate=True)
    if len(der) != 44 or not der.startswith(bytes.fromhex("302a300506032b6570032100")):
        raise ValueError("Expected an Ed25519 public key.")
    key = work / "release-public.pem"
    with key.open("xb") as target:
        target.write(pem)
    try:
        command = ["openssl", "pkeyutl", "-verify", "-rawin", "-pubin", "-inkey", str(key),
                   "-sigfile", str(work / "release.sig"), "-in", str(work / "release.json")]
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=15, env={"PATH": os.defpath, "LC_ALL": "C"})
    except FileNotFoundError as exc:
        raise ValueError("Install OpenSSL to verify the release.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError("OpenSSL timed out while checking the release.") from exc
    finally:
        key.unlink()
    if result.returncode:
        raise ValueError("The release signature could not be verified.")


def _release_workspace(work):
    work = Path(work)
    info = work.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022):
        raise ValueError("Use a private staging directory owned by this account.")
    return work


def load_release(source, public_key_pem: bytes, expected_manifest_sha256: str, work: Path) -> dict:
    """Authenticate the release declaration before requesting the archive."""
    work = _release_workspace(work)
    if not isinstance(expected_manifest_sha256, str) or not _RELEASE_DIGEST.fullmatch(expected_manifest_sha256):
        raise ValueError("The trusted installer must specify a release digest.")
    with _release_stream(source, "release.json") as stream:
        _, digest = _release_transfer(stream, work / "release.json", 16384)
    if digest != expected_manifest_sha256:
        raise ValueError("The release manifest differs from this installer’s pinned version.")
    with _release_stream(source, "release.sig") as stream:
        size, _ = _release_transfer(stream, work / "release.sig", 64)
    if size != 64:
        raise ValueError("The release signature is incomplete.")
    _release_verify_key(public_key_pem, work)
    return _release_manifest((work / "release.json").read_bytes())


class _ReleaseTarReader:
    """Count inflated bytes, including tar metadata and padding."""

    def __init__(self, stream):
        self.stream = stream
        self.remaining = _RELEASE_EXPANDED_LIMIT

    def read(self, n):
        chunk = self.stream.read(min(self.remaining + 1, n))
        self.remaining -= len(chunk)
        if self.remaining < 0:
            raise ValueError("The expanded archive exceeds the installation limit.")
        return chunk


def _release_inventory(root, actual):
    required = _RELEASE_LAUNCHERS | {"BUILD.json", "SHA256SUMS"}
    if not required.issubset(actual):
        raise ValueError("Parallax launchers or build information are missing.")
    for name in _RELEASE_LAUNCHERS:
        if not (root / name).stat().st_mode & stat.S_IXUSR:
            raise ValueError(f"The launcher {name} must be executable.")
    expected = {}
    for row in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, sep, name = row.partition("  ")
        if not sep or not _RELEASE_DIGEST.fullmatch(digest) or not name or name in expected:
            raise ValueError("Invalid or duplicate file in the package inventory.")
        expected[name] = digest
    del actual["SHA256SUMS"]
    if expected != actual:
        raise ValueError("The package inventory does not match the extracted files.")
    build = json.loads((root / "BUILD.json").read_text(encoding="utf-8"))
    if not isinstance(build, dict) or build.get("platform") != "linux-x86_64":
        raise ValueError("The packaged build is for a different platform.")


def _release_file_limit(relative):
    return {"SHA256SUMS": 8 << 20, "BUILD.json": 1 << 20}.get(relative, _RELEASE_MEMBER_LIMIT)


def check_inventory(app: Path) -> None:
    """Check an installed tree after the caller has pinned its SHA256SUMS digest."""
    root = _release_workspace(app)
    pending, actual = [root], {}
    budget = _RELEASE_EXPANDED_LIMIT
    while pending:
        folder = pending.pop()
        for item in folder.iterdir():
            relative = item.relative_to(root).as_posix()
            info = item.lstat()
            if (not relative.isprintable() or "\\" in relative or relative.count("/") >= 79
                    or info.st_uid != os.geteuid() or info.st_mode & 0o7022):
                raise ValueError("Unexpected path or permissions in the installed Parallax folder.")
            if stat.S_ISDIR(info.st_mode):
                pending.append(item)
                continue
            budget -= info.st_size
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or budget < 0
                    or info.st_size > _release_file_limit(relative) or len(actual) >= _RELEASE_ENTRY_LIMIT):
                raise ValueError("Unexpected object or size in the installed Parallax folder.")
            with _release_stream(folder, item.name) as stream:
                actual[relative] = hashlib.file_digest(stream, "sha256").hexdigest()
    _release_inventory(root, actual)


def _release_extract(archive, root):
    actual, seen = {}, set()
    folders = {root}

    def ensure_folder(folder):
        if folder not in folders:
            ensure_folder(folder.parent)
            folder.mkdir(mode=0o700)
            folders.add(folder)

    with gzip.open(archive, "rb") as stream:
        reader = _ReleaseTarReader(stream)
        with tarfile.open(fileobj=reader, mode="r|") as package:
            for entry in package:
                path = entry.name.split("/")
                if (len(seen) >= _RELEASE_ENTRY_LIMIT or entry.name in seen
                        or not entry.name.isprintable() or "\\" in entry.name
                        or path[0] != "Parallax" or len(path) > 80
                        or any(part in ("", ".", "..") for part in path)
                        or entry.mode & 0o7000 or entry.sparse is not None):
                    raise ValueError("Unexpected path, mode or duplicate in the Parallax archive.")
                seen.add(entry.name)
                target = root.joinpath(*path[1:])
                if entry.isdir() and entry.size == 0:
                    ensure_folder(target)
                    continue
                if len(path) < 2 or entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE):
                    raise ValueError("The Parallax archive may contain only regular files and directories.")
                relative = "/".join(path[1:])
                if not 0 <= entry.size <= _release_file_limit(relative):
                    raise ValueError("A file in the archive exceeds the installation limit.")
                ensure_folder(target.parent)
                with package.extractfile(entry) as contents:
                    count, digest = _release_transfer(contents, target, entry.size)
                if count != entry.size:
                    raise ValueError("The archive ended before the file was complete.")
                target.chmod(0o755 if entry.mode & 0o100 else 0o644)
                actual[relative] = digest
        # Consume the gzip trailer so truncation and CRC failures remain visible.
        while reader.read(65536):
            pass
    _release_inventory(root, actual)


def unpack_release(source, manifest: dict, work: Path, report=print) -> Path:
    """Use the verified manifest from load_release in the same private staging directory."""
    work = _release_workspace(work)
    pinned = _release_manifest((work / "release.json").read_bytes())
    if pinned != manifest:
        raise ValueError("The selected release changed during setup.")
    archive, root = work / pinned["archive"], work / "Parallax"
    report("Checking the Parallax download" if not isinstance(source, Path) else "Checking the local archive")
    with _release_stream(source, pinned["archive"]) as stream:
        size, digest = _release_transfer(stream, archive, pinned["bytes"])
    if size != pinned["bytes"] or digest != pinned["sha256"]:
        raise ValueError("The archive does not match the verified release.")
    report("Verifying the files in the Linux build")
    root.mkdir(mode=0o700)
    try:
        _release_extract(archive, root)
    except BaseException as exc:
        shutil.rmtree(root)
        if isinstance(exc, (tarfile.TarError, EOFError, gzip.BadGzipFile, zlib.error)):
            raise ValueError("The verified archive could not be unpacked.") from exc
        raise
    return root


def stage_release(source, public_key_pem: bytes, expected_manifest_sha256: str, work: Path,
                  report=print) -> Path:
    manifest = load_release(source, public_key_pem, expected_manifest_sha256, work)
    return unpack_release(source, manifest, work, report)


RELEASE_SOURCE = 'https://parallaxinblood.com/releases/0.1.0-beta.2/linux-x86_64'
RELEASE_KEY = b'-----BEGIN PUBLIC KEY-----\nMCowBQYDK2VwAyEA5jsgWre8mVcKSqrqCYnqu/i2MzWNAuX1tqjRZS84T3A=\n-----END PUBLIC KEY-----\n'
RELEASE_VERSION = '0.1.0-beta.2'
RELEASE_MANIFEST = '75fd8fe9053ad163d832649adb2474b8c01fc3c283d802d822662389bb6deb5c'
RELEASE_INVENTORY = 'a456fd2c54679ab177b0bf7d018cc039dd78013826ff22813f2f2049273970be'


"""Installer entry point. build_release.py prepends release verification and the pinned release constants."""

import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

# A managed launcher always names the installation relative to its own physical location.
# Never depend on the user's current directory, profile or games folder to find the engine.
_LAUNCHER = b'''#!/bin/sh
set -eu
self=$(readlink -f -- "$0")
here=${self%/*}
case "${1-}" in
  start) shift ;;
  "") ;;
  studio) ;;
  --help|-h) printf '%s\\n' 'parallax start [agent or options]    Set up a coding agent' 'parallax studio                      Open Studio' 'parallax start --message             Print setup instructions'; exit 0 ;;
  *) echo 'Choose parallax start or parallax studio. Use parallax --help for examples.' >&2; exit 2 ;;
esac
if [ "${1-}" = studio ]; then
    # Keep first-run preferences outside an otherwise empty games folder.
    : "${PARALLAX_HOME:=${here%/*}/settings}"
    case "$PARALLAX_HOME" in
        /?*) ;;
        *) echo 'Choose an absolute settings path for PARALLAX_HOME.' >&2; exit 2 ;;
    esac
    if [ -L "$PARALLAX_HOME" ]; then
        echo 'Use a settings directory without a symbolic link.' >&2; exit 2
    fi
    (umask 077 && mkdir -p -- "$PARALLAX_HOME")
    export PARALLAX_HOME
fi
exec "$here/Parallax/start" "$@"
'''
_INSTALL_GROUP = "parallax-in-blood"


def _visible(path):
    text = os.fspath(path)
    if not text or not text.isprintable() or not Path(text).is_absolute() or ".." in Path(text).parts:
        raise ValueError("Choose an absolute installation folder with a printable name.")
    return Path(text)


def _check_host():
    if sys.platform != "linux" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("This release requires Linux on an x86-64 computer.")
    if sys.version_info < (3, 11):
        raise ValueError("This release needs Python 3.11 or newer.")
    for program in ("readlink", "dirname", "mkdir", "python3"):
        if not shutil.which(program):
            raise ValueError(f"Install {program} first, then run setup again.")
    if not all(name in globals() for name in ("RELEASE_SOURCE", "RELEASE_VERSION", "RELEASE_KEY", "RELEASE_MANIFEST",
                                              "RELEASE_INVENTORY", "check_inventory", "stage_release")):
        raise ValueError("This is the installer source. Run the assembled release installer.")


def _prefix_layout(prefix):
    # Relative symlink targets stay valid when an entire prefix is moved.
    link = prefix / "bin" / "parallax"
    versions = prefix / "share" / _INSTALL_GROUP
    slot = versions / RELEASE_MANIFEST
    return link, slot, "../share/" + _INSTALL_GROUP + "/" + RELEASE_MANIFEST + "/launcher"


def _safe_paths(prefix):
    if prefix == Path("/"):
        raise ValueError("Choose a personal installation folder instead of the system root.")
    for directory in (prefix, prefix / "bin", prefix / "share", prefix / "share" / _INSTALL_GROUP):
        if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
            raise ValueError(f"Existing path left alone at {directory}. Choose a different --prefix.")


def _read_link(link, wanted, allow_switch):
    if not link.is_symlink():
        if link.exists():
            raise ValueError(f"Existing command kept at {link}. Choose another --prefix.")
        return None
    current = os.readlink(link)
    if current == wanted:
        return current
    pattern = r"\.\./share/" + _INSTALL_GROUP + r"/[0-9a-f]{64}/launcher"
    prior = link.parent / current
    if (not re.fullmatch(pattern, current) or prior.parent.is_symlink() or prior.is_symlink()
            or not prior.is_file() or prior.stat().st_size != len(_LAUNCHER)
            or prior.read_bytes() != _LAUNCHER):
        raise ValueError(f"Existing shortcut kept at {link}. Choose another --prefix.")
    if not allow_switch:
        raise ValueError("A different Parallax release is active. Use --switch to keep that release "
                         "and point this launcher at the new one, or choose another --prefix.")
    return current


def _runtime(app):
    """Inspect the verified native programs before activating a new launcher."""
    programs = json.loads((app / "BUILD.json").read_bytes()).get("programs")
    expected = {"parallax", "forge", "survey", "play", "character", "sound", "picture", "player"}
    if not isinstance(programs, dict) or not expected.issubset(programs):
        raise ValueError("The kit lacks runtime information for the Studio programs.")
    try:
        host = os.confstr("CS_GNU_LIBC_VERSION") or ""
    except (OSError, ValueError):
        host = ""
    version = re.fullmatch(r"glibc ([0-9]+(?:\.[0-9]+)+)", host)
    loader = next((p for p in (Path("/lib64/ld-linux-x86-64.so.2"),
                               Path("/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2")) if p.is_file()), None)
    if not version or not loader:
        raise ValueError("This release requires a Linux x86-64 system with glibc.")
    available = tuple(map(int, version[1].split(".")))
    for name in sorted(expected):
        binary = app / "parallax/bin" / name
        record = programs[name]
        needed = record.get("glibc") if isinstance(record, dict) else None
        if (not isinstance(needed, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", needed)
                or not binary.is_file() or not os.access(binary, os.X_OK)):
            raise ValueError(f"Cannot verify the packaged {name} program.")
        if available < tuple(map(int, needed.split("."))):
            raise ValueError(f"{name} requires glibc {needed} or newer. This system has {host}.")
        # The loader lists dependencies without entering the program or opening a display.
        linked = subprocess.run([loader, "--list", binary], capture_output=True, timeout=8,
                                env={"LC_ALL": "C", "PATH": os.defpath})
        if linked.returncode or b"not found" in linked.stdout:
            detail = linked.stderr.decode(errors="replace").strip().splitlines()
            message = detail[0].split("error while loading shared libraries: ")[-1] if detail else ""
            raise ValueError(f"Cannot load the libraries for {name}. {message} "
                             "Install the missing runtime dependency and retry setup.")


def _checked_app(slot):
    """Never reuse a directory on the strength of its name or its own manifest alone."""
    app, launcher = slot / "Parallax", slot / "launcher"
    listing = app / "SHA256SUMS"
    if (slot.is_symlink() or app.is_symlink() or launcher.is_symlink() or listing.is_symlink()
            or not listing.is_file() or listing.stat().st_size > 16 << 20
            or hashlib.sha256(listing.read_bytes()).hexdigest() != RELEASE_INVENTORY
            or not launcher.is_file() or launcher.stat().st_size != len(_LAUNCHER)
            or launcher.read_bytes() != _LAUNCHER or not os.access(launcher, os.X_OK)):
        raise ValueError(f"Could not verify the existing installation at {slot}. It was kept intact.")
    check_inventory(app)
    return app


def _link_install(link, target, previous):
    if previous == target:
        return
    if previous is None:
        # Creation fails closed if an unrelated command has appeared since preflight.
        link.symlink_to(target)
        return
    with tempfile.TemporaryDirectory(prefix=".parallax-link-", dir=link.parent) as tmp:
        replacement = Path(tmp) / "next"
        replacement.symlink_to(target)
        if not link.is_symlink() or os.readlink(link) != previous:
            raise ValueError("The existing launcher changed during setup. Run the check again.")
        os.replace(replacement, link)


def _output(text):
    print(text, flush=True)


def _install_confirmed(prefix, source, switch):
    import fcntl
    link, slot, target = _prefix_layout(prefix)
    slot.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    link.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    _safe_paths(prefix)
    with contextlib.ExitStack() as close:
        fd = os.open(slot.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        close.callback(os.close, fd)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Another Parallax setup is running here. Try again when it finishes.") from error
        previous = _read_link(link, target, switch)
        reuse = slot.is_symlink() or slot.exists()
        if reuse:
            try:
                app = _checked_app(slot)
            except (ValueError, OSError) as error:
                raise ValueError(f"{error} Existing files were preserved. "
                                 "To install separately, retry with a different --prefix.") from error
            _runtime(app)
        else:
            if not shutil.which("openssl"):
                raise ValueError("Install OpenSSL with Ed25519 support and retry.")
            with tempfile.TemporaryDirectory(prefix=".parallax-", dir=slot.parent) as tmp:
                work = Path(tmp)
                app = stage_release(source, RELEASE_KEY, RELEASE_MANIFEST, work, report=_output)
                if app != work / "Parallax":
                    raise ValueError("Unexpected package root.")
                # Only the verified application and its local launcher survive staging.
                staged = work / "install"
                staged.mkdir(mode=0o700)
                app.rename(staged / "Parallax")
                launcher = staged / "launcher"
                launcher.write_bytes(_LAUNCHER)
                launcher.chmod(0o755)
                _runtime(_checked_app(staged))
                if slot.exists() or slot.is_symlink():
                    raise ValueError("Another installation appeared during setup. Run the check again.")
                staged.rename(slot)
        _link_install(link, target, previous)
        _output("Existing installation verified. No download needed." if reuse else "Studio installed.")
    return link


def _installer_main(argv=None):
    parser = argparse.ArgumentParser(description="Install Parallax in Blood for this user and choose an agent.")
    parser.add_argument("--prefix", type=Path, default=Path.home() / ".local",
                        help="Personal installation prefix (default ~/.local)")
    parser.add_argument("--offline", type=Path, metavar="RELEASE_DIR",
                        help="Read the same pinned, signed release from a local directory")
    parser.add_argument("--yes", action="store_true", help="Confirm the installation only")
    parser.add_argument("--install-only", action="store_true", help="Skip agent setup and leave Studio closed")
    parser.add_argument("--switch", action="store_true",
                        help="Make this version active while retaining a previously managed release")
    args = parser.parse_args(argv)
    _check_host()
    prefix = _visible(args.prefix)
    source = _visible(args.offline) if args.offline is not None else RELEASE_SOURCE
    link, slot, target = _prefix_layout(prefix)
    _safe_paths(prefix)
    previous = _read_link(link, target, args.switch)
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    if not interactive and not (args.yes and args.install_only):
        raise ValueError("Use an interactive terminal or confirm installation with --yes --install-only. "
                         "Agent setup requires its own permission.")
    _output(f"Parallax in Blood  {RELEASE_VERSION}\n")
    _output(f"Source     {source}")
    _output(f"Install    {slot.parent}")
    _output(f"Launcher   {link}")
    _output("Setup leaves your shell profile, games and agent permissions alone.")
    switching = previous is not None and previous != target
    if switching:
        _output("This will point the launcher at this release and keep the previous installation.")
    if not args.yes:
        query = "Verify this installation?" if slot.is_dir() else "Install this release?"
        if switching:
            query = "Switch to this release?"
        if input(query + " [y/N] ").strip().lower() not in ("y", "yes"):
            _output("Cancelled. No files changed.")
            return 0
    link = _install_confirmed(prefix, source, args.switch)
    quoted = shlex.quote(str(link))
    _output(f"Start      {quoted} start")
    _output(f"Studio     {quoted} studio")
    if args.install_only:
        return 0
    _output("")
    os.execv(link, [str(link), "start"])


if __name__ == "__main__":
    try:
        raise SystemExit(_installer_main())
    except (KeyboardInterrupt, EOFError):
        print("\nSetup interrupted. Run the installer again to check its state.", file=sys.stderr)
        raise SystemExit(1)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"Parallax setup stopped. {error}", file=sys.stderr)
        raise SystemExit(1)
