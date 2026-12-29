"""project_code: a game's own rules in Blood, in the folder game/ of its project.

tools/game_code.py checks, builds and runs the code, GAMECODE.md is the guide for
authors. This file keeps the code, and makes sure that replay, playtest and
export run it only after exactly these bytes were built.
"""
import json
import re
import time

if __package__:
    from . import game_code, px_release as release
    from . import project_mcp as pm
else:
    import game_code
    import project_mcp as pm
    import px_release as release

check = pm.check
# False would mean that the desktop player cannot run the code. It would show another game.
DESKTOP = True
SAVED = 512 << 10
TOKEN = r"[0-9]{19}-[0-9a-f]{12}\.code"
FILE = r"[a-z][a-z0-9_]{0,63}\.blood"
WORLD = "Own code does not work in a game inside a large world in this version. Take out the folder game, or the large world."


def cache_of(root):
    """Builds are kept beside the projects. root may be a private copy inside the library."""
    library = next((folder.parent for folder in root.parents if folder.name.startswith(".mcp-")), root.parent)
    return library / ".mcp-code"


def known(sdk, project, files):
    home = cache_of(project.root) / game_code.key_of(sdk, files)
    return game_code.cached(home, game_code.code_hash(files))


def state(root):
    """What project_inspect says about a project with own code."""
    try:
        files = game_code.sources(root)
    except ValueError as error:
        return {"code": {"problem": str(error)}}
    return {"code": {"hash": game_code.code_hash(files), "files": sorted(files), "guide": "GAMECODE.md"}} if files else {}


def stage(root, dest):
    """Stage the complete validated set or its refusal. A broken game can still be edited.
    A reserved invalid source name also prevents the players mistaking it for a data-only game."""
    try:
        files = game_code.sources(root)
    except game_code.CodeError as error:
        files = {game_code.REFUSAL: str(error).encode("utf-8", errors="replace")[:1024]}
    stage_files(dest, files)


def stage_files(dest, files):
    if files:
        (dest / "game").mkdir(parents=True)
        for name, data in files.items():
            (dest / "game" / name).write_bytes(data)


def built(sdk, project):
    """The finished build of a project's code, or None without own code. This never builds."""
    files = game_code.sources(project.root)
    if not files:
        return None
    check(len(project.levels) == 1, "Own code works in games with one level in this version. This game has several.")
    check(not pm.world_module().in_game(project), WORLD)
    made = known(sdk, project, files)
    check(made, "The code in game/ was not built yet or its build changed. Call project_code with action=build first.")
    return made


def told(errors):
    return " ".join(f"{e['file']}:{e['line']}: {e['message']}" if e["file"] else e["message"] for e in errors[:4])


def run(sdk, project, made, args):
    """replay or pilot with the project's own code. When the code stops the game, say where and why."""
    report, what = game_code.run(sdk, project.root, cache_of(project.root), made, args)
    if what:
        place = f"{what['file']}:{what['line']}: " if what["file"] else ""
        when = f" This was in tick {what['tick']}." if what["tick"] is not None and "tick" not in what["message"] else ""
        said = " The code said: " + " | ".join(what["said"][-6:]) if what["said"] else ""
        raise ValueError(f"The code in game/ stopped the game. {place}{what['message']}{when}{said}")
    return report


def module(sdk, project):
    """The browser module with the project's code, or None without own code."""
    made = built(sdk, project)
    if not made:
        return None
    check(made["wasm"], made["note"] or "There is no browser module of the code in game/.")
    return game_code.web_bytes(pm.Path(made["wasm"]).parent)


def findings(sdk, project):
    """For project_check: this only compiles."""
    found = {"issues": [], "warnings": []}
    try:
        files = game_code.sources(project.root)
    except ValueError as error:
        found["issues"].append({"code": "own_code", "message": str(error)})
        return found
    if files:
        if len(project.levels) > 1:
            found["issues"].append({"code": "own_code", "message": "Own code works in games with one level in this version."})
        if pm.world_module().in_game(project):
            found["issues"].append({"code": "own_code", "message": WORLD})
        for e in game_code.check(sdk, project.root, cache_of(project.root))["errors"]:
            found["issues"].append({"code": "own_code", "message": told([e]) + (f" {e['hint']}" if e.get("hint") else "")})
        if not found["issues"] and not known(sdk, project, files):
            found["warnings"].append({"code": "own_code", "message": "The code in game/ compiles and is not built yet. project_code action=build "
                                                                     "does that. Replay, playtest and export need it."})
    return found


def put(folder, files):
    """Make the .blood files of game/ exactly these. Everything else in the folder stays."""
    folder.mkdir(exist_ok=True)
    pm.directory(folder)
    for name, data in files.items():
        if not (folder / name).is_file() or (folder / name).read_bytes() != data:
            release.atomic_write_text(folder / name, data.decode())
    for path in list(folder.glob("*.blood")):
        if path.name not in files:
            path.unlink()
    if not any(folder.iterdir()):
        folder.rmdir()


def restore(root, token):
    """A snapshot is project data. Never use its keys as paths until the whole set is checked."""
    check(re.fullmatch(TOKEN, token), "Invalid code snapshot name.")
    # JSON can escape one byte as six characters, plus the names and punctuation.
    raw = pm.read(pm.directory(root / ".mcp-history") / token, 6 * game_code.BYTES + 80 * game_code.FILES)
    doc = json.loads(raw, object_pairs_hook=pm.unique)
    check(isinstance(doc, dict) and len(doc) <= game_code.FILES and all(isinstance(v, str) for v in doc.values()),
          "Invalid code snapshot. Choose another token.")
    files = {name: text.encode() for name, text in doc.items()}
    game_code.validate(files)
    check(token.endswith("-" + game_code.code_hash(files)[:12] + ".code"),
          "The code snapshot changed. Choose another token.")
    return files


def save(root, old, new):
    """Replace the code, and keep what was there under a token."""
    game_code.validate(new)
    text = json.dumps({name: data.decode() for name, data in old.items()}, separators=(",", ":"))
    history = root / ".mcp-history"
    history.mkdir(exist_ok=True, mode=0o700)
    pm.storage(history, available=True)
    token = f"{time.time_ns():019d}-{game_code.code_hash(old)[:12]}.code"
    release.atomic_write_text(history / token, text)
    try:
        put(root / "game", new)
    except BaseException:
        put(root / "game", old)
        (history / token).unlink()
        raise
    return token


def tokens(root):
    history = root / ".mcp-history"
    return sorted((p.name for p in history.iterdir() if re.fullmatch(TOKEN, p.name)), reverse=True)[:16] if history.is_dir() else []


def answer(sdk, root, project, files):
    return {"project": root.name, "revision": project.revision, "code": game_code.code_hash(files) if files else None,
            "files": {name: len(data.decode().splitlines()) for name, data in sorted(files.items())},
            "built": bool(files) and known(sdk, project, files) is not None}


def tool(sdk, root, args, tmp):
    """One call of project_code."""
    action = args["action"]
    needs = {"write": {"files"}, "restore": {"token"}, "build": {"code"}}.get(action, set())
    takes = needs | {"read": {"names"}, "write": {"code"}, "restore": {"code"}}.get(action, set())
    given = args.keys() - {"project", "action"}
    check(needs <= given and given <= takes, f"{action} takes " + (", ".join(sorted(takes)) or "nothing else") + ".")
    with pm.lock(root, action in ("write", "restore")):
        project = pm.Project(root)
        check(project.doc.get("play") == "game", "This needs a game project. Call project_make_game first, or create one with template=game.")
        files = game_code.sources(root)
        now = game_code.code_hash(files) if files else None
        if action in ("write", "restore", "build"):
            check(args.get("code") == now, "The code is not what you saw" + (f": it is {now} now. Read it, and give this hash as code." if files else
                                           ": this project has no code in game/ yet. Leave code out."))
        extra = {}
        if action in ("write", "restore"):
            check(len(project.levels) == 1, "Own code works in games with one level in this version. This game has several.")
            if action == "write":
                names = [f["name"] for f in args["files"]]
                check(len(set(names)) == len(names), "Two files have the same name.")
                new = {**files, **{f["name"]: f["text"].encode() for f in args["files"] if "text" in f}}
                for f in args["files"]:
                    if "text" not in f:
                        check(f["name"] in files, f"There is no {f['name']} to remove. A file to write needs text.")
                        del new[f["name"]]
            else:
                new = restore(root, args["token"])
            if new != files:
                extra["before"] = save(root, files, new)
                project = pm.Project(root)
            files = new
        if action == "read":
            names = args.get("names", sorted(files))
            check(set(names) <= files.keys(), f"There is no {', '.join(sorted(set(names) - files.keys()))} in game/. It has {', '.join(sorted(files)) or 'nothing'}.")
            check(sum(len(files[n]) for n in names) <= SAVED, "That is more than 512 KB. Name fewer files.")
            extra["text"] = {n: files[n].decode() for n in names}
            if saved := tokens(root):
                extra["earlier"] = saved
            if missing := game_code.missing_tools():
                extra["missing"] = missing
            if not files:
                extra["message"] = "No own code yet. GAMECODE.md in the SDK is the guide. " + game_code.SIGNATURES
    if action != "read" and files:
        # Compile exactly the bytes checked under the lock. Never re-read the
        # source folder or copy unrelated models, levels and sound files.
        copy = tmp / root.name
        stage_files(copy, files)
        made = game_code.check(sdk, copy, cache_of(copy)) if action != "build" else game_code.build(sdk, copy, cache_of(copy))
        extra.update({k: made[k] for k in ("ok", "errors", "tests", "note") if made.get(k) or k in ("ok", "errors")})
        if action == "build" and made["ok"]:
            extra["next"] = "project_replay, project_playtest and project_export run this code now. project_replay also says where the code stops a game."
    return {**answer(sdk, root, project, files), **extra}
