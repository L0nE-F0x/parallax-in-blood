"""Offline release helpers for px. No network or implicit key discovery."""

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import stat
import subprocess
import tarfile
import tempfile
import zipfile


# Copied from each release's SHA256SUMS.txt. Trusting a feed alone
# is insufficient here because install probes the extracted compiler binary.
COMPILERS = {
    "0.0.24": {
        "linux-x86_64": "e17a873659d8efbc8b772a50fdfda5d4caa34918f03d69b7bbc519028aceda94",
        "linux-arm64": "668b100fa33ad18a6ecd06977bf758c0c24eccdcdf2ea8f813d37d83c7f483d9",
        "macos-arm64": "092cfc0b1a1b47b59e237d0ccf419a0c39ccc57e2f88b348fea947490574fac7",
        "windows-x86_64": "4ccd1918b849cb54553112a2b00e8241a4e9b2b5f195dd6adef20937a86e1ab2",
    },
    "0.0.25": {
        "linux-x86_64": "0c5e90877eda2a174500dbe02f37b35b0c5e771a7e60919b3eb42cb517fd7e84",
        "linux-arm64": "68a0dd09f4386ee8a39c4120857e015fc94afa1830ca98341bb7a0fb294b2249",
        "macos-arm64": "d480f13c805a11a829297fd5dcc9cb0cef71fbcbbacae87725dd3edaabdbe566",
        "windows-x86_64": "5a1b0c39c73243f5371d05e60f9f9880255f1d8e3b5069a86c4c77f4bf81b914",
    },
    "0.0.26": {
        "linux-x86_64": "48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6",
        "linux-arm64": "5dfb7513c951b806aa32caf6c2bfedefd07e509571634624f5f27062ad219870",
        "macos-arm64": "d057a989731a975d68da322a5cee546b72dff5a0553ae9a7df0bf3cdbe2bf028",
        "windows-x86_64": "99ce754484151e748bb0a02d67c5e2889c25ba56f1b1a805a28bc4d96d3f3cbb",
    },
}
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?"
PIN = re.compile(r'(?m)^([ \t]*toolchain\s*:\s*")(' + VERSION + r')"')
CROSS_TARGETS = ("aarch64-apple-darwin", "x86_64-pc-windows-msvc",
                 "aarch64-unknown-linux-gnu", "wasm32-wasip1")
HOST_BINARIES = tuple(name + (".exe" if os.name == "nt" else "") for name in ("parallax", "forge"))

SURVEY_BINARY = "survey.exe" if os.name == "nt" else "survey"
AGENT_BINARIES = (*HOST_BINARIES, SURVEY_BINARY)
# What making, checking, playing and handing out games needs. pack_studio.py ships the same.
STUDIO_BINARIES = (*AGENT_BINARIES, *(name + (".exe" if os.name == "nt" else "") for name in ("play", "character", "sound", "picture", "player")))
PROGRAM_SETS = {frozenset(names): names for names in (HOST_BINARIES, AGENT_BINARIES, STUDIO_BINARIES)}


def host():
    system = {"Darwin": "macos"}.get(platform.system(), platform.system().lower())
    arch = platform.machine().lower()
    return system + "-" + {"amd64": "x86_64", "aarch64": "arm64"}.get(arch, arch)


def check_binary(path):
    """Check native executable family and architecture without running it."""
    with path.open("rb") as f:
        header = f.read(64)
        if header.startswith(b"\x7fELF\x02\x01") and header[16:18] in (b"\x02\0", b"\x03\0"):
            machine = int.from_bytes(header[18:20], "little")
            if {62: "linux-x86_64", 183: "linux-arm64"}.get(machine) == host():
                return
        if header[:8] == bytes.fromhex("cffaedfe0c000001") and host() == "macos-arm64":
            return
        if header[:2] == b"MZ" and host() == "windows-x86_64":
            f.seek(int.from_bytes(header[60:64], "little"))
            if f.read(6) == b"PE\0\0\x64\x86":
                return
    raise ValueError(f"Expected a {host()} binary: {path}")


def copy_host(source, dest, hashes=None, *, with_survey=False, with_studio=False):
    names = STUDIO_BINARIES if with_studio else AGENT_BINARIES if with_survey else HOST_BINARIES
    if hashes is not None:
        if frozenset(hashes) not in PROGRAM_SETS:
            raise ValueError("Invalid host executable set")
        names = PROGRAM_SETS[frozenset(hashes)]
    dest.mkdir()
    result = {}
    for name in names:
        path = source / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing regular release executable: {path}")
        target = dest / name
        shutil.copyfile(path, target)
        result[name] = sha256_file(target)
        if hashes is not None and result[name] != hashes[name]:
            raise ValueError(f"SHA-256 mismatch for {name}")
        check_binary(target)
        target.chmod(0o755)
    return result


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def atomic_write_text(path, content):
    atomic_write_bytes(path, content.encode("utf-8"))


def atomic_write_bytes(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp-{secrets.token_hex(8)}"
    try:
        with open(tmp, "xb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def atomic_write_json(path, obj):
    atomic_write_text(path, json.dumps(obj, indent=2, sort_keys=True) + "\n")


def sdk_versions(root):
    package = (root / "package.blood").read_text(encoding="utf-8")
    workspace = (root / "workspace.blood").read_text(encoding="utf-8")
    versions = re.findall(r'(?m)^\s*version\s*:\s*"(' + VERSION + r')"', package)
    pins = PIN.findall(workspace)
    if len(versions) != 1 or len(pins) != 1:
        raise ValueError("Expected one engine version and one workspace toolchain pin")
    return versions[0], pins[0][1]


def verify_file(path, digest):
    if sha256_file(path) != digest:
        raise ValueError(f"SHA-256 mismatch for {path}")


def compare_slot(expected, installed):
    """Verify every distributed file before reactivating a slot. Preserve local builds."""
    for path in expected.rglob("*"):
        target = installed / path.relative_to(expected)
        if target.is_symlink() or path.is_dir() != target.is_dir():
            raise ValueError(f"Invalid installed slot entry: {target}")
        if path.is_file():
            if not target.is_file() or (os.access(path, os.X_OK) and not os.access(target, os.X_OK)):
                raise ValueError(f"Missing or inaccessible installed file: {target}")
            verify_file(target, sha256_file(path))


def compiler_metadata(version):
    digest = COMPILERS.get(version, {}).get(host())
    if not digest:
        raise ValueError(f"No trusted compiler pin for Blood {version} on {host()}")
    suffix = ".zip" if os.name == "nt" else ".tar.gz"
    return {"platform": host(), "filename": f"blood-{version}-{host()}{suffix}", "sha256": digest}


def openssl_signature(feed, key, sign=False):
    """Verify/sign the exact manifest bytes with an explicit OpenSSL key."""
    signature = str(feed) + ".sig"
    command = ["openssl", "pkeyutl", "-rawin", "-inkey", str(Path(key).resolve()), "-in", str(feed)]
    if sign:
        command.extend(["-sign", "-out", signature])
    else:
        command.extend(["-verify", "-pubin", "-sigfile", signature])
    proc = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    if proc.returncode:
        raise ValueError("Release signing failed" if sign else "Release signature verification failed")


def read_feed(feed, public_key):
    if feed.stat().st_size > 65536:
        raise ValueError("Release manifest exceeds 64 KiB")
    data = feed.read_bytes()
    if public_key:
        # Verify the same bytes we parse. OpenSSL Ed25519 needs a seekable input.
        with tempfile.TemporaryDirectory(prefix="px-verify-") as tmp:
            copy = Path(tmp) / "manifest"
            copy.write_bytes(data)
            sig = Path(str(feed) + ".sig")
            if not sig.is_file() or sig.stat().st_size > 8192:
                raise ValueError("Missing or invalid release signature")
            Path(str(copy) + ".sig").write_bytes(sig.read_bytes())
            openssl_signature(copy, public_key)
    elif Path(str(feed) + ".sig").exists():
        raise ValueError("Signed feed requires --public-key from a trusted source")
    obj = json.loads(data)
    if not isinstance(obj, dict) or obj.get("schema") not in (1, 2):
        raise ValueError("Unsupported release manifest")
    if obj["schema"] == 2 and not public_key:
        raise ValueError("Compiler bundles require --public-key from a trusted source")
    for field in ("engine_version", "blood_toolchain", "kit_sha256", "kit_url"):
        if not isinstance(obj.get(field), str) or not obj[field]:
            raise ValueError(f"Release feed missing required field '{field}'")
    if obj["schema"] == 2:
        if obj.get("compiler") != compiler_metadata(obj["blood_toolchain"]):
            raise ValueError("Compiler pin or platform mismatch")
        if obj["kit_url"] != "parallax-kit.tar.gz":
            raise ValueError("Bundle must reference its local kit")
        if "host" in obj:
            binaries = obj["host"]
            if (not isinstance(binaries, dict) or frozenset(binaries) not in PROGRAM_SETS
                    or any(not isinstance(h, str) or not re.fullmatch("[0-9a-f]{64}", h)
                           for h in binaries.values())):
                raise ValueError("Expected pinned Parallax and Forge executables, optionally with Survey or all programs")
    return obj


def checked_member(name):
    # Reject aliases that have different meanings across host platforms.
    parts = name.rstrip("/").split("/")
    if any(p in ("", ".", "..") or "\\" in p or ":" in p for p in parts):
        raise ValueError(f"Unsafe archive path: {name}")
    return Path(*parts)


def safe_extract_tar(archive, dest):
    # Private, empty staging directories only. No links, devices or setuid bits.
    count = total = 0
    with tarfile.open(archive, "r|gz") as tf:
        for entry in tf:
            count += 1
            total += entry.size
            if count > 50000 or total > 1024 ** 3:
                raise ValueError("Archive exceeds extraction limits")
            out = dest / checked_member(entry.name)
            if entry.isdir():
                out.mkdir(parents=True, exist_ok=True)
            elif entry.isfile():
                out.parent.mkdir(parents=True, exist_ok=True)
                with tf.extractfile(entry) as src, out.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                out.chmod(0o755 if entry.mode & stat.S_IXUSR else 0o644)
            else:
                raise ValueError(f"Unsupported archive member: {entry.name}")
    if not count:
        raise ValueError("Empty kit archive")


def stage_compiler(archive, stage, version, target):
    expected = compiler_metadata(version)
    copy = stage / expected["filename"]
    shutil.copyfile(archive, copy)
    verify_file(copy, expected["sha256"])
    target.mkdir(parents=True)
    if os.name == "nt":
        # Only the pinned Windows release is accepted.
        with zipfile.ZipFile(copy) as z:
            for member in z.infolist():
                checked_member(member.filename)
                if stat.S_ISLNK(member.external_attr >> 16):
                    raise ValueError("Compiler archive contains a link")
            z.extractall(target)
    else:
        safe_extract_tar(copy, target)
    for name in ("LICENSE", "THIRD-PARTY-NOTICES.md", "UNICODE-LICENSE.txt", "std-store/sysroot.k2"):
        if not (target / name).is_file():
            raise ValueError(f"Incomplete Blood toolchain, missing {name}")
    binary = target / ("blood.exe" if os.name == "nt" else "blood")
    proc = subprocess.run([binary, "--version"], cwd=target, text=True, capture_output=True,
                          env=dict(os.environ, BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1"), timeout=15)
    if proc.returncode or not re.match(r"blood " + re.escape(version) + r"(?:\s|$)", proc.stdout or proc.stderr):
        raise ValueError(f"Compiler failed Blood {version} version check")
    return binary


# Only these project members participate. Personal scenes, assets and code
# cannot be named by a malformed journal or touched during rollback.
PROJECT_FILES = ("sdk", "parallax.json", "workspace.blood", "parallax.json.bak", "workspace.blood.bak")


def recover_project(project, *, staged=False):
    tx = project / ".px-upgrade"
    if tx.is_symlink() or not tx.is_dir():
        raise ValueError("No recoverable project upgrade")
    for name in ("old", "new", "journal.json"):
        if (tx / name).is_symlink():
            raise ValueError("Unexpected link in upgrade journal")
    journal = tx / "journal.json"
    if not staged and not journal.is_file():
        raise ValueError("Missing upgrade journal. Inspect the staging directory before removing it.")
    if journal.is_file():
        present = json.loads(journal.read_bytes())
        if (not isinstance(present, list) or present[:3] != list(PROJECT_FILES[:3])
                or any(item not in PROJECT_FILES for item in present)):
            raise ValueError("Malformed upgrade journal")
        # Idempotent if an interrupted recovery itself needs to be retried.
        for name in reversed(PROJECT_FILES):
            old, new, live = tx / "old" / name, tx / "new" / name, project / name
            if old.exists() or name not in present:
                if live.exists() and not new.exists():
                    os.replace(live, new)
                if old.exists():
                    os.replace(old, live)
        journal.unlink()
    shutil.rmtree(tx)


def replace_project(project, stage):
    """Stage all changes, retain the original SDK, roll back any failed rename."""
    history = project / ".px-history"
    if history.is_symlink() or any((project / n).is_symlink() for n in PROJECT_FILES):
        raise ValueError("Project metadata and SDK must be local files or directories")
    history.mkdir(exist_ok=True)
    if not (project / "sdk").is_dir():
        raise ValueError("Expected a vendored sdk directory")
    for name in PROJECT_FILES[1:]:
        node = project / name
        if node.exists() and not node.is_file():
            raise ValueError(f"Expected a regular file: {node}")
    tx = project / ".px-upgrade"
    try:
        tx.mkdir()
    except FileExistsError:
        raise ValueError("Upgrade pending. If no writer is active, use recover-project first.")
    try:
        new, old = tx / "new", tx / "old"
        new.mkdir()
        old.mkdir()
        stage(new)
        for name in ("parallax.json", "workspace.blood"):
            shutil.copy2(project / name, new / (name + ".bak"))
        present = [n for n in PROJECT_FILES if (project / n).exists()]
        atomic_write_json(tx / "journal.json", present)
        for name in PROJECT_FILES:
            if name in present:
                os.replace(project / name, old / name)
            os.replace(new / name, project / name)
        snapshot = history / secrets.token_hex(12)
        os.replace(tx, snapshot)
        return snapshot.name
    except BaseException:
        if tx.exists():
            recover_project(project, staged=True)
        raise


def restore_snapshot(project, snapshot):
    if not re.fullmatch(r"[0-9a-f]{24}", snapshot):
        raise ValueError("Invalid snapshot ID")
    root = project / ".px-history" / snapshot
    saved = root / "old"
    if root.is_symlink() or saved.is_symlink() or not saved.is_dir():
        raise ValueError("Missing project snapshot")

    def stage(new):
        shutil.copytree(saved / "sdk", new / "sdk", symlinks=True)
        for name in ("parallax.json", "workspace.blood"):
            shutil.copy2(saved / name, new / name)

    return replace_project(project, stage)


def check_windows_host(root, objects, work, env):
    """Compile the FFI host with Linux Wine headers and compare COFF symbol sets."""
    out = work / "host"
    out.mkdir()
    declared = (root / "package.blood").read_text()
    sources = [root / path for path in re.findall(r'"([a-zA-Z_0-9/]+\.c)"', declared)]
    if not sources:
        raise ValueError("No declared C sources")
    # Wine's CRT lacks one SAL annotation used in SDL3's printf/scanf headers.
    # This affects a source annotation only. The target still defines Win32 macros.
    subprocess.run(["clang", "--target=x86_64-pc-windows-msvc", "-isystem", "/usr/include/wine/msvcrt",
                    "-isystem", "/usr/include/wine/windows", "-isystem", "/usr/include",
                    "-D_Scanf_format_string_impl_=", "-std=c17", "-Wall", "-Wextra", "-Werror",
                    "-c", *sources], cwd=out, env=env, check=True)

    def symbols(directory, mode):
        paths = sorted(directory.glob("*.o")) + sorted(directory.glob("*.obj"))
        report = subprocess.check_output(["llvm-nm", mode, *paths], text=True)
        return set(re.findall(r"(?m) [UT] (px_\w+)$", report))

    required = symbols(objects, "--undefined-only")
    available = symbols(out, "--defined-only")
    if not required or not required.issubset(available):
        raise ValueError(f"Incomplete Blood / C host symbols: {sorted(required - available)}")
    print(f"Windows COFF | {len(sources)} C objects, {len(required)} Blood px_* references resolved by name")
