"""Check, build and run a project's own code: the Blood files in its game/ folder.

GAMECODE.md is the guide for authors. The project's files replace the package
`game` in a copy of the runtime, and the result is one program that plays, checks
and saves like bin/play, and one browser module that replaces play.wasm.

    game_code.py check PROJECT --cache FOLDER
    game_code.py build PROJECT --cache FOLDER

Building runs the project's tests and the program runs its code, so call these
only for code whose author the user trusts. The code itself gets no files, no
network, no other programs and no C: its package has no rights, and the compiler
enforces that.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile

if __package__:
    from . import px
else:
    import px

ROOT = Path(__file__).resolve().parents[1]
EXT = ".exe" if os.name == "nt" else ""
RUNTIME = ("play", "gamerun", "playtest", "assets", "regions", "squares", "codeweb", "engine", "figures", "soundfile")
FILES, BYTES = 64, 1 << 20
CACHE_BYTES = 1 << 30
OWN = "parallax.blood"                      # the runtime's file in the package game
REFUSAL = ".parallax-refused.blood"          # invalid by design, in a private copy only
ATTRIBUTES = ("derive", "inline", "overflow", "budget", "repr")
OPTIONAL = ("begin", "progress", "likeness", "migrate")
TICK_LIMIT, TICK_MOST = 20, 1000            # microseconds
STEPS = 64_000                              # that the compiler counts in one
OUR_STEPS = 100_000_000                     # ten times what our own rules needed at most
SIGNATURES = """The game needs these two in namespace game:
@derive(bind.Pack)
pub struct Game { }
pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) { w.step(keys) }"""


class CodeError(ValueError):
    """What an author can act on. `errors` has the places."""
    def __init__(self, message, errors=()):
        super().__init__(message)
        self.errors = list(errors)


def refuse(ok, message):
    if not ok:
        raise CodeError(message)


# ---- Reading the project -------------------------------------------------------

def validate(files):
    """One policy for a folder on disk, proposed edits and restored snapshots."""
    refuse(len(files) <= FILES and sum(map(len, files.values())) <= BYTES,
           f"The code has more than {FILES} files or 1 MB.")
    for name, data in files.items():
        where = f"game/{name}"
        if name == REFUSAL:
            raise CodeError(data[:1024].decode(errors="replace") or "Cannot stage the code in game/.")
        refuse(re.fullmatch(r"[a-z][a-z0-9_]{0,63}\.blood", name),
               f"{where[:85]}: use small letters, digits and _ in the name.")
        refuse(name not in ("package.blood", "workspace.blood", OWN),
               f"{where}: Parallax writes this file itself. Choose another name.")
        try:
            text = data.decode()
        except UnicodeDecodeError:
            raise CodeError(f"{where} is not UTF-8 text.") from None
        inspect(where, text)
    if files:
        save_format(files)


def sources(project):
    """{name: bytes} of game/*.blood. Never silently drop a rule."""
    folder = Path(project) / "game"
    try:
        info = folder.lstat()
    except FileNotFoundError:
        return {}
    refuse(stat.S_ISDIR(info.st_mode), "game must be a folder of its own, not a link.")
    out, total = {}, 0
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.scandir(folder) as entries:
        for path in entries:
            where = f"game/{path.name}"
            refuse(not path.is_symlink(), f"{where} is a link. Put the file itself there.")
            refuse(not path.is_dir(follow_symlinks=False), f"{where} is a folder. Keep all code directly in game/.")
            if not path.name.endswith(".blood"):
                continue
            with os.fdopen(os.open(path.path, flags), "rb") as file:
                info = os.fstat(file.fileno())
                refuse(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                       f"{where} is not a normal file. Put a copy here instead of a link.")
                refuse(len(out) < FILES and info.st_size <= BYTES - total, f"The code has more than {FILES} files or 1 MB.")
                data = file.read(info.st_size + 1)
                refuse(len(data) == info.st_size, f"{where} changed while reading it. Try again.")
            total += len(data)
            out[path.name] = data
    validate(out)
    return out


def inspect(where, text):
    """What the compiler would allow and a game must not do. This looks at plain text, also in
    comments: one refusal too many is better than a way around it."""
    def stop(at, message):
        raise CodeError(f"{where}:{text.count(chr(10), 0, at) + 1}: {message}")

    found = re.search(r"\bperf\b", text)
    if found:
        stop(found.start(), "A game cannot ask for the real time (perf), or no two runs would be the same. Count ticks with w.tick().")
    found = re.search(r"\bstd\s*\.\s*hot\b", text)
    if found:
        stop(found.start(), "std.hot reads and writes memory by its number, which a game must not do. Use a list or a Map.")
    # @export could replace a function that the whole program relies on, such as malloc.
    for found in re.finditer(r"(?<!\w)@(\w*)", text):
        if found[1] not in ATTRIBUTES:
            stop(found.start(), f"@{found[1]} is not for games. Possible are @{', @'.join(ATTRIBUTES)}.")
    names = list(re.finditer(r"^\s*namespace\b[ \t]*([^\s;/]*)", text, re.M))
    if not names:
        stop(0, "The file must begin with `namespace game`.")
    for found in names:
        if found[1] != "game":
            stop(found.start(1), "All code of a project is in one namespace. Write `namespace game`.")


def code_hash(files):
    """Names what the user agreed to: every byte of the project's code."""
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(f"{name}\0{len(files[name])}\0".encode() + files[name])
    return h.hexdigest()


def tick_limit(files):
    for name in sorted(files):
        found = re.search(r"^pub const TICK_LIMIT:u32 = ([0-9_]+)", files[name].decode(), re.M)
        if found:
            n = int(found[1].replace("_", "") or 0)
            refuse(1 <= n <= TICK_MOST, f"game/{name}: TICK_LIMIT is in microseconds and goes from 1 to {TICK_MOST}.")
            return n
    return TICK_LIMIT


# ---- The copy that is compiled -------------------------------------------------

# Keep the old identifier readable. The old match could include the code of
# a following function when the packed type fitted on a single line.
DERIVE = re.compile(r"@derive\(([^()]*)\)")
DECLARATION = re.compile(r"\s*(?:(?:pub|priv)\s+)?(?:struct|enum)\s+\w+[^@{}]*\{")
LEGACY = re.compile(r"\s*(?:pub |priv )?(?:struct|enum) \w+[^@{]*\{")
VERSION = re.compile(r"^[ \t]*(?:(?:pub|priv)[ \t]+)?const[ \t]+SAVE_VERSION\b", re.M)
VALUE = re.compile(r"[ \t]*pub[ \t]+const[ \t]+SAVE_VERSION[ \t]*:[ \t]*u32[ \t]*=[ \t]*([0-9_]+)[ \t\r]*")
COMMENT = re.compile(r'//[^\n]*|/\*(?:[^*]|\*(?!/))*(?:\*/|\Z)|"(?:\\.|[^"\\])*(?:"|\\?\Z)', re.S)


def previous_layout(text):
    """Match the earlier compiler copy for valid declarations. A file of
    one-line types need only be read once, even when no closing line follows."""
    types, start, last = [], 0, text.rfind("\n}")
    for match in DERIVE.finditer(text):
        if match.start() < start or "bind.Pack" not in match[1]:
            continue
        block = LEGACY.match(text, match.end())
        if block and block.end() <= last:
            start = text.find("\n}", block.end()) + 2
        else:
            # Earlier fallback took the last closing brace on this or the next line.
            line = text.find("\n", match.end())
            stop = text.find("\n", line + 1) if line >= 0 else -1
            at = text.rfind("}", match.end(), stop if stop >= 0 else len(text))
            if at < 0:
                continue
            start = at + 1
        types.append(text[match.start():start])
    return layout_id(types)


def layout_id(types):
    return int.from_bytes(hashlib.sha256("\0".join(sorted(types)).encode()).digest()[:4], "little") | 1


def unquoted(text):
    """Mask comments and strings without shifting any offsets or line numbers."""
    return COMMENT.sub(lambda m: re.sub(r"[^\n]+", lambda w: " " * len(w[0]), m[0]), text)


def save_format(files):
    """Only packed declarations belong to the layout. Blood validates the values."""
    types, version, migration = [], 0, False
    for name in sorted(files):
        text = files[name].decode()
        masked = unquoted(text)
        start = 0
        for match in DERIVE.finditer(masked):
            if match.start() < start or not re.search(r"\bbind\s*\.\s*Pack\b", match[1]):
                continue
            block = DECLARATION.match(masked, match.end())
            if not block:
                continue
            depth, start = 1, block.end()
            while depth and start < len(masked):
                depth += (masked[start] == "{") - (masked[start] == "}")
                start += 1
            types.append(text[match.start():start])
        migration |= bool(re.search(r"^pub fn migrate\s*\(", masked, re.M))
        for decl in VERSION.finditer(masked):
            line = masked.count("\n", 0, decl.start()) + 1
            stop = masked.find("\n", decl.end())
            found = VALUE.fullmatch(masked, decl.start(), stop if stop >= 0 else len(masked))
            value = found[1].replace("_", "") if found else ""
            refuse(not version and 0 < len(value) <= 10 and 1 <= int(value) <= 4294967295,
                   f"game/{name}:{line}: Set pub const SAVE_VERSION:u32 = 1 once. Use a positive whole number up to 4294967295.")
            version = int(value)
    text = "\n".join(files[n].decode() for n in sorted(files))
    shape = layout_id(types or [text])
    legacy = previous_layout(text) if not version else shape
    return dict(version=version, layout=shape, migrate=migration,
                **({"previous_layout": legacy} if legacy != shape else {}))


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise RuntimeError(f"tools/game_code.py does not fit gamerun: {old!r}")
    return text.replace(old, new)


def staged(sdk, files, purpose):
    """{path: bytes} of the workspace for "play", "wasm" or "trace"."""
    sdk = Path(sdk)
    out = {}
    for package in RUNTIME:
        for path in sorted((sdk / package).glob("*.blood")):
            if not path.name.endswith("_tests.blood"):
                out[f"{package}/{path.name}"] = path.read_bytes()
    out["game/package.blood"] = (sdk / "game/package.blood").read_bytes()
    out["workspace.blood"] = ('Workspace {\n    members: ["%s"]\n    toolchain: "%s"\n}\n'
                              % ('", "'.join(("game", *RUNTIME)), px.PINNED_BLOOD)).encode()
    extras = (sdk / "game" / OWN).read_text()
    everything = "\n".join(unquoted(files[n].decode()) for n in sorted(files))
    for name in OPTIONAL:
        if re.search(rf"^pub fn {name}\s*\(", everything, re.M):
            extras, n = re.subn(rf"(^///.*\n)*^pub fn {name}\(.*\n", "", extras, flags=re.M)
            if n != 1:
                raise RuntimeError(f"game/{OWN} has no {name}")
    out[f"game/{OWN}"] = extras.encode()
    out.update({f"game/{n}": data for n, data in files.items()})

    limit = tick_limit(files)
    schema = save_format(files)
    shape = schema["layout"]
    legacy = schema.get("previous_layout", shape)
    built = out["gamerun/built.blood"].decode()
    built = replace_once(built, "OWN_CODE:bool = false", "OWN_CODE:bool = true")
    built = replace_once(built, "SHAPE:u32 = 0", f"SHAPE:u32 = {shape}")
    built = replace_once(built, "PREVIOUS_LAYOUT:u32 = 0", f"PREVIOUS_LAYOUT:u32 = {legacy}")
    built = replace_once(built, "SAVE_VERSION:u32 = 0", f"SAVE_VERSION:u32 = {schema['version']}")
    built = replace_once(built, "CODE_COST:u64 = 0", f"CODE_COST:u64 = {limit * 1000}")
    if purpose == "trace":
        built = replace_once(built, "priv fn note(_tick:u32) {}", "priv fn note(tick:u32) { let _=dbg(tick) }")
    out["gamerun/built.blood"] = built.encode()
    # The desktop checks compiler steps. The linked Wasm build below uses
    # a function and loop counter to avoid instrumenting every expression.
    if purpose != "wasm":
        run = out["gamerun/run.blood"].decode()
        run = replace_once(run, "// LIMIT opening\n", "@budget(max_steps: 2000000000)\n")
        for name in ("turn", "likeness"):
            run = replace_once(run, f"// LIMIT {name}\n", f"@budget(max_steps: {OUR_STEPS + limit * STEPS})\n")
        out["gamerun/run.blood"] = run.encode()
        course = out["gamerun/course.blood"].decode()
        course = replace_once(course, "// LIMIT migrate\n", "@budget(max_steps: 2000000000)\n")
        out["gamerun/course.blood"] = course.encode()
    return out


def key_of(sdk, files):
    h = hashlib.sha256(px.PINNED_BLOOD.encode() + Path(__file__).read_bytes())
    for purpose in ("play", "wasm"):
        for name, data in sorted(staged(sdk, files, purpose).items()):
            h.update(f"{name}\0{len(data)}\0".encode() + data)
    return h.hexdigest()[:32]


# ---- The compiler --------------------------------------------------------------

def find_linker():
    """wasm-ld for browser exports, or None."""
    named = os.environ.get("BLOOD_WASM_LD")
    if named:
        return named if os.access(named, os.X_OK) else None
    found = shutil.which("wasm-ld")
    if not found and shutil.which("rustc"):
        try:
            home = subprocess.run(["rustc", "--print", "sysroot"], capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
        found = next((str(p) for p in sorted(Path(home).glob("lib/rustlib/*/bin/gcc-ld/wasm-ld")) if os.access(p, os.X_OK)), None)
    return found


def missing_tools():
    """Sentences about what this computer lacks for own code."""
    out = []
    if not px.find_blood():
        out.append(f"Blood {px.PINNED_BLOOD} is missing. Set BLOOD to the compiler.")
    clang = shutil.which("clang")
    if not clang:
        out.append("clang is missing. Install the package clang, version 16 or newer.")
    else:
        try:
            text = subprocess.run([clang, "--version"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            text = ""
        found = re.search(r"version (\d+)", text)
        if found and int(found[1]) < 16:
            out.append(f"clang {found[1]} is too old. Install the package clang, version 16 or newer.")
    if not find_linker():
        out.append("wasm-ld is missing, which browser exports need. Install the package lld.")
    return out


class Workshop:
    """One folder with the staged copy and the compiler's store, for one build at a time."""

    def __init__(self, cache):
        self.cache = Path(cache).absolute()
        self.work = self.cache / "work"

    def __enter__(self):
        self.cache.mkdir(parents=True, exist_ok=True)
        self.lock = open(self.cache / "lock", "a+b")
        if os.name == "posix":
            import fcntl
            fcntl.flock(self.lock, fcntl.LOCK_EX)
        if self.work.exists() and folder_size(self.work) > CACHE_BYTES:
            shutil.rmtree(self.work)
        for name in ("home/cache", "tmp", "out"):
            (self.work / name).mkdir(parents=True, exist_ok=True)
        return self

    def __exit__(self, *_):
        self.lock.close()

    def stage(self, sdk, files, purpose):
        """Each purpose has a folder of its own. In a shared one, Blood 0.0.24 needs
        6 s more for the tests after every check. Files that did not change keep their time, and all others go."""
        files = staged(sdk, files, purpose)
        root = self.source = self.work / purpose
        for path in sorted(root.rglob("*"), reverse=True) if root.exists() else ():
            name = path.relative_to(root).as_posix()
            if path.is_dir() and not path.is_symlink():
                with contextlib.suppress(OSError):
                    path.rmdir()
            elif name not in files or path.is_symlink() or path.read_bytes() != files[name]:
                path.unlink()
        for name, data in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_bytes(data)

    def blood(self, *args, timeout=300):
        compiler = px.find_blood()
        refuse(compiler, f"Own code needs Blood {px.PINNED_BLOOD}. Set BLOOD to the compiler.")
        prefix, seen = [], self.work
        if any((p / ".git").exists() for p in self.work.parents):
            # Blood keeps its store outside of Git. Show it the folder at another place.
            refuse(shutil.which("bwrap"), "This library lies inside a Git folder. Install the package bubblewrap, or move the library.")
            seen = Path("/tmp/parallax-code")
            prefix = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
                      "--bind", str(self.work), str(seen), "--chdir", str(seen / self.source.name), "--die-with-parent"]
        env = {k: v for k, v in os.environ.items() if not k.startswith("BLOOD_")}
        # Keep the operator’s compiler override when isolating the Blood store.
        if os.environ.get("BLOOD_CC"):
            env["BLOOD_CC"] = os.environ["BLOOD_CC"]
        env.update(BLOOD_OFFLINE="1", BLOOD_TOOLCHAIN="local", BLOOD_CACHE_DIR=str(seen / "home/cache/blood"),
                   XDG_CACHE_HOME=str(seen / "home/cache"), HOME=str(seen / "home"), TMPDIR=str(seen / "tmp"))
        linker = find_linker()
        if linker:
            env["BLOOD_WASM_LD"] = linker
        try:
            return subprocess.run([*prefix, str(compiler), *args], cwd=self.source, env=env, timeout=timeout,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
        except subprocess.TimeoutExpired:
            raise CodeError(f"The compiler did not finish within {timeout} seconds.") from None


def folder_size(folder):
    return sum(p.lstat().st_size for p in Path(folder).rglob("*") if not p.is_dir())


# ---- What the compiler says ----------------------------------------------------

PLACE = re.compile(r" at ([\w./-]+\.blood):(\d+)(?::(\d+))?")


def one_error(text):
    """A diagnostic of the compiler as {file, line, column, message, hint}."""
    head, _, rest = text.partition("\n")
    place = PLACE.search(head)
    hint = re.search(r"^\s*hint: (.*)", rest, re.M)
    message = head[:place.start()] if place else head
    message = re.sub(r"^\[\w+\] rejected ", "", message)
    # The name of the function at the end repeats what the line says.
    message = re.sub(r" \([\w.: /-]+\)$", "", message).strip()
    return {"file": place[1] if place else "", "line": int(place[2]) if place else 0,
            "column": int(place[3] or 0) if place else 0, "message": message, "hint": hint[1].strip() if hint else ""}


def errors_of(report, files):
    """The author's own mistakes first. One in our files means that a part is missing."""
    found = [one_error(d) for d in report.get("diagnostics", []) if " rejected " in d.partition("\n")[0]]
    mine = [e for e in found if e["file"].startswith("game/") and e["file"] != f"game/{OWN}"]
    if mine:
        return mine[:20]
    if not found:
        return []
    everything = "\n".join(unquoted(files[n].decode()) for n in sorted(files))
    first = next((n for n in sorted(files) if re.search(r"^pub fn tick\b", files[n].decode(), re.M)), sorted(files)[0])
    at = re.search(r"^pub fn tick\b", files[first].decode(), re.M)
    line = files[first].decode().count("\n", 0, at.start()) + 1 if at else 1
    return [{"file": f"game/{first}", "line": line, "column": 1, "message": SIGNATURES if not at or not re.search(
        r"^pub struct Game\b", everything, re.M) else "The runtime cannot call this game. " + SIGNATURES,
        "hint": found[0]["message"]}]


def check_in(shop, sdk, files):
    if not files:
        return [{"file": "game/game.blood", "line": 0, "column": 0, "message": "There is no code yet. " + SIGNATURES, "hint": ""}]
    shop.stage(sdk, files, "check")
    result = shop.blood("check", "--json")
    try:
        report = json.loads(result.stdout)
    except ValueError:
        raise CodeError("The compiler gave no answer. " + last_words(result.stderr)) from None
    if report.get("ok") is True and result.returncode == 0:
        return []
    return errors_of(report, files) or [{"file": "", "line": 0, "column": 0, "message": "The compiler refused the code. "
                                         + last_words("\n".join(report.get("diagnostics", [])) + str(report.get("message") or "") + result.stderr), "hint": ""}]


def tests_in(shop, files):
    """The project's own tests: how many passed, and an error for every other."""
    if not any(re.search(r'^(@\S+\s+)*test "', d.decode(), re.M) for d in files.values()):
        return 0, []
    result = shop.blood("test", "game", "--json")
    try:
        report = json.loads(result.stdout)
    except ValueError:
        raise CodeError("The tests gave no answer. " + last_words(result.stderr)) from None
    out = []
    for row in report.get("choices", []):
        seen = row.get("observation") or {}
        if row.get("refusal"):
            out.append(one_error(row["refusal"]))
        elif seen.get("stop") not in ("Complete", None):
            what = failure(seen.get("detail", "") + seen.get("stderr", ""), 1) or {}
            out.append({"file": what.get("file", ""), "line": what.get("line", 0), "column": 0,
                        "message": f"Test \"{row['name'].partition('.')[2]}\" failed: {what.get('message') or seen.get('stop')}", "hint": ""})
    out += [one_error(t) for t in report.get("refusals", []) if isinstance(t, str)]
    if not out and report.get("ok") is not True:
        out.append({"file": "", "line": 0, "column": 0, "message": "The tests did not pass. " + last_words(result.stderr), "hint": ""})
    return int(report.get("passed", 0)), out[:20]


def last_words(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " ".join(lines[-3:])[-400:]


# ---- For the tools ---------------------------------------------------------------

def check(sdk, project, cache):
    """Only compiles: {"ok", "errors"}. Nothing of the project runs."""
    try:
        files = sources(project)
        with Workshop(cache) as shop:
            errors = check_in(shop, sdk, files)
    except CodeError as e:
        errors = e.errors or [place_in(str(e))]
    return {"ok": not errors, "errors": errors}


def place_in(message):
    found = re.match(r"(game/[\w.-]+)(?::(\d+))?: (.*)", message, re.S)
    return {"file": found[1] if found else "", "line": int(found[2] or 0) if found else 0, "column": 0,
            "message": found[3] if found else message, "hint": ""}


def build(sdk, project, cache):
    """{"ok", "errors", "code", "tests", "play", "wasm", "note"}. The two paths name
    finished files in the cache. This runs the tests that the project has."""
    out = {"ok": False, "errors": [], "code": None, "tests": 0, "play": None, "wasm": None, "note": ""}
    try:
        files = sources(project)
        out["code"] = code_hash(files)
        if not files:
            out["errors"] = check_in(None, sdk, files)
            return out
        home = Path(cache).absolute() / key_of(sdk, files)
        with Workshop(cache) as shop:
            existing = cached(home, out["code"])
            if existing and (existing["wasm"] or not find_linker()):
                return existing
            out["errors"] = check_in(shop, sdk, files) or make(shop, sdk, files, home)
            if out["errors"]:
                return out
            trim(shop.cache, home)
            # Only a successful build can authorize bytes, never a cache hit.
            remember(home.name, home / "report.json", "code-reports")
            remember(out["code"], home / f"play{EXT}")
            made = cached(home, out["code"])
            refuse(made, "The build could not be verified. Check the cache and try again.")
            return made
    except CodeError as e:
        out["errors"] = e.errors or [place_in(str(e))]
        return out


def notes_folder():
    """Where Studio looks for programs with own code: the folder that SDL gives it for this
    user. Nothing that comes with a project can write there."""
    home = Path.home()
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
    elif sys.platform == "darwin":
        base = home / "Library/Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    return base / "Parallax" / "Games" / "code"


def plain(path, limit):
    """Bound reads of notes and build results as in play_code.blood."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    refuse(not path.is_symlink(), "Linked build file.")
    with os.fdopen(os.open(path, flags), "rb") as file:
        info = os.fstat(file.fileno())
        refuse(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit, "Invalid build file.")
        data = file.read(info.st_size + 1)
        refuse(len(data) == info.st_size, "Build file changed while reading.")
        return data


def remember(code, program, kind="code"):
    """Keep hashes in the user's data folder, never in the project. play_code.blood reads the desktop note."""
    folder = notes_folder().with_name(kind)
    folder.mkdir(parents=True, exist_ok=True)
    note = f"{hashlib.sha256(plain(program, 64 << 20)).hexdigest()}\n{program}\n"
    path = folder / code
    for old in folder.iterdir():            # builds that are gone
        if not re.fullmatch("[0-9a-f]{32}|[0-9a-f]{64}", old.name):
            continue
        with contextlib.suppress(OSError, IndexError, ValueError):
            if not Path(plain(old, 8192).decode().splitlines()[1]).is_file():
                old.unlink()
    with tempfile.NamedTemporaryFile("w", dir=folder, delete=False, encoding="utf-8") as file:
        file.write(note)
    os.replace(file.name, path)


def approved(code, kind="code", limit=64 << 20):
    """Only trust an artifact matching the local build record, including its path."""
    digest, path = plain(notes_folder().with_name(kind) / code, 8192).decode().splitlines()
    data = plain(Path(path), limit)
    refuse(hashlib.sha256(data).hexdigest() == digest, "Build changed.")
    return Path(path), data


def web_bytes(home):
    """Check the same bytes that will be embedded in the exported game."""
    report_path, raw = approved(home.name, "code-reports", 8192)
    refuse(report_path == home / "report.json", "The build moved. Rebuild this game.")
    data = plain(home / "play.wasm", 64 << 20)
    refuse(hashlib.sha256(data).hexdigest() == json.loads(raw)["wasm"], "Browser module changed. Rebuild this game.")
    return data


def cached(home, code):
    """Read-only lookup for MCP. A library containing a cache is not a local build record."""
    try:
        report_path, raw = approved(home.name, "code-reports", 8192)
        if report_path != home / "report.json" or approved(code)[0] != home / f"play{EXT}":
            return None
        report = json.loads(raw)
        web = home / "play.wasm"
        if report["wasm"]:
            web_bytes(home)
        return dict(ok=True, errors=[], code=code, tests=report["tests"], note=report["note"],
                    play=str(home / f"play{EXT}"), wasm=str(web) if report["wasm"] else None)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def built_program(project):
    """The program for the desktop export, or None without own code. Never builds."""
    files = sources(project)
    if not files:
        return None
    try:
        return approved(code_hash(files))[0]
    except (OSError, ValueError):
        pass
    raise CodeError("The code in game/ was not built on this computer yet, or changed since. Call project_code with "
                    "action=build, or run tools/game_code.py build PROJECT --cache FOLDER.")


def make(shop, sdk, files, home):
    """Everything in `home`, or the errors of the project's tests."""
    made = shop.work / "out"
    shutil.rmtree(made, ignore_errors=True)
    made.mkdir()
    shop.stage(sdk, files, "play")
    program(shop, "build", "--release", "playtest.main", "-o", f"../out/play{EXT}")
    tests, errors = tests_in(shop, files)
    if errors:
        return errors
    note = ""
    if find_linker():
        shop.stage(sdk, files, "wasm")
        program(shop, "build", "codeweb", "--target", "wasm32-unknown-unknown", "--emit", "cdylib", "--release", "--opt", "2", "--lto", "full", "-o", "../out/linked.wasm")
        # Use the matching Blood reader from this build. Never put an
        # unmetered linked module under a name that an export could select.
        try:
            guarded = subprocess.run([made / f"play{EXT}", "guard-web", made / "linked.wasm", made / "play.wasm"],
                                     capture_output=True, stdin=subprocess.DEVNULL, timeout=40)
        except subprocess.TimeoutExpired:
            raise CodeError("The browser step limit could not be installed in time. The build was discarded.") from None
        refuse(guarded.returncode == 0, "Could not limit the browser module. " +
               guarded.stderr[:300].decode("utf-8", "replace").strip())
        (made / "linked.wasm").unlink()
    else:
        note = "There is no browser module, because wasm-ld is missing. Install the package lld."
    wasm = hashlib.sha256(plain(made / "play.wasm", 64 << 20)).hexdigest() if not note else None
    (made / "report.json").write_text(json.dumps({"tests": tests, "note": note, "wasm": wasm}))
    shutil.rmtree(home, ignore_errors=True)
    os.replace(made, home)
    return []


def program(shop, *args):
    result = shop.blood(*args)
    if result.returncode:
        raise CodeError("The code is correct, but the program could not be built. " + last_words(result.stderr))


def trim(cache, keep):
    """The oldest builds go when all together are too large."""
    homes = sorted((p for p in cache.iterdir() if re.fullmatch(r"[0-9a-f]{32}", p.name) and p != keep),
                   key=lambda p: p.stat().st_mtime)
    size = folder_size(keep) + sum(folder_size(p) for p in homes)
    for path in homes:
        if size <= CACHE_BYTES:
            break
        size -= folder_size(path)
        shutil.rmtree(path, ignore_errors=True)


REASONS = {
    "division_by_zero": "A whole number was divided by zero.",
    "integer_overflow": "A whole number got too large or too small for its type.",
    "shift_out_of_bounds": "A number was shifted by more bits than it has.",
    "bounds_check": "The code asked for a part of a list or text that is not there.",
    "arena_out_of_memory": "The game asked for more memory than there is for it.",
}


def reason(text, words):
    """The compiler's word for a trap as a sentence."""
    index = re.search(r"index (\d+) out of bounds for len (\d+)", text)
    if index:
        n, size = int(index[1]), int(index[2])
        n -= 1 << 64 if n >> 63 else 0
        return f"The code asked for item {n} of a list with {size} items. Counting starts at 0."
    if text.startswith("assert"):
        values = re.search(r"^blood failure: .*\n(.* (?:[!=<>]=?|is) .*)", words, re.M)
        return "An assert did not hold" + (f": {values[1].strip()}." if values else ".")
    return REASONS.get(text.split(" ", 1)[0], "")


def failure(words, returncode):
    """What a program said when the project's code stopped it, or None:
    {file, line, message, tick, said}. The build that looks for a mistake also
    knows the tick, and `said` has the lines of dbg from the project."""
    if not returncode:
        return None
    notes = [(m[1], int(m[2]), m[3]) for m in re.finditer(r"^(\S+\.blood):(\d+): (.*)", words, re.M)]
    ticks = [int(text) for file, _, text in notes if file == "gamerun/built.blood" and text.isdigit()]
    said = [f"{file}:{line}: {text}" for file, line, text in notes if file.startswith("game/")]
    out = {"file": "", "line": 0, "message": "", "tick": ticks[-1] if ticks else None, "said": said[-20:]}
    rule = re.search(r"^game: (.*)", words, re.M)
    if rule:
        tick = re.search(r"\btick (\d+)", rule[1])
        out.update(message=rule[1], tick=int(tick[1]) if tick else out["tick"])
        return out
    trap = re.search(r"^blood (?:trap|failure): (.*)", words, re.M)
    if not trap and returncode > 0 and "overflow" not in words:
        return None
    text = trap[1] if trap else ""
    place = re.search(r"(?: at |\()([\w./-]+\.blood):(\d+)\)?", text)
    if place and place[1].startswith("game/"):
        out["file"], out["line"] = place[1], int(place[2])
    if "budget" in text:
        out["message"] = ("A tick took too long: a loop without end, or more work than TICK_LIMIT allows. "
                          f"Raise it with `pub const TICK_LIMIT:u32 = {TICK_LIMIT * 2}`, in microseconds, up to {TICK_MOST}.")
    elif "stack overflow" in words or returncode == -signal.SIGSEGV:
        out["message"] = "The game used up its stack. Usually the code calls itself without end, or too deeply."
    elif returncode in (-signal.SIGABRT, -getattr(signal, "SIGKILL", 9)):
        out["message"] = REASONS["arena_out_of_memory"]
    else:
        out["message"] = reason(text, words) or (text or "The game stopped without a reason").rstrip(".") + "."
    inside = re.search(r"#\d+ game_(game\.\w+)", words)
    if not out["file"] and inside:
        out["message"] += f" It happened in or below {inside[1]}."
    return out


def run(sdk, project, cache, built, args, timeout=60):
    """One bin/play command with the built game: (report, None) or (None, failure).
    After a failure the same run goes through a second build that knows the tick."""
    refuse(built_program(project) == Path(built["play"]), "The game's build changed. Check it again.")
    result = call(built["play"], args, timeout)
    if result.returncode == 0:
        return json.loads(result.stdout), None
    what = failure(result.stderr, result.returncode)
    if what is None:
        raise CodeError(last_words(result.stderr) or "The game stopped without a reason.")
    files = sources(project)
    if code_hash(files) == built["code"]:
        tracer = Path(built["play"]).with_name(f"trace{EXT}")
        try:
            ready = approved(tracer.parent.name, "code-traces")[0] == tracer
        except (OSError, ValueError):
            ready = False
        if not ready and tracer.parent.is_dir():
            with Workshop(cache) as shop:
                shop.stage(sdk, files, "trace")
                if shop.blood("build", "--dev", "playtest.main", "-o", f"../out/trace{EXT}").returncode == 0:
                    os.replace(shop.work / "out" / tracer.name, tracer)
                    remember(tracer.parent.name, tracer, "code-traces")
                    ready = True
        if ready:
            again = call(tracer, args, timeout * 5)
            what = failure(again.stderr, again.returncode) or what
    return None, what


def call(path, args, timeout):
    try:
        return subprocess.run([str(path), *map(str, args)], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              errors="replace", timeout=timeout, env={k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT", "TMPDIR")})
    except subprocess.TimeoutExpired:
        raise CodeError(f"The game did not finish within {timeout} seconds.") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("check", "build"))
    parser.add_argument("project", type=Path)
    parser.add_argument("--cache", type=Path, required=True)
    args = parser.parse_args()
    report = (check if args.command == "check" else build)(ROOT, args.project, args.cache)
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
