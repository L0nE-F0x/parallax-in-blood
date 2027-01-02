"""Local scene proposals shared by Studio, the CLI and opt-in MCP leads.

The SDK runs this script with isolated Python, never imports the project,
and reads exactly one tab-separated header and an optional native PNG.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time
import zlib

if __package__:
    from . import project_mcp as p
else:
    if __name__ == "__main__":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    import project_mcp as p

BOARD = ".mcp-team.json"
# Sixteen full game scenes with their operations fit in the queue.
CAPACITY, RETAIN, MAX_BYTES = 16, 64, 3 << 20
DIGEST = p.WRITE["revision"]
SUMMARY = p.pattern("[ -~]{1,160}")
STAMP = p.integer(1, (1 << 63) - 1)
RECORD = {"token": DIGEST, **p.TEAM_LABEL, "summary": SUMMARY, "time_ns": STAMP,
          "decision": p.choice("approved", "rejected", "uncertain"),
          "snapshot": p.pattern(p.SNAPSHOT), "revision": DIGEST}
PENDING = {**p.TEAM_LABEL, "revision": DIGEST, "operations": p.OPERATIONS,
           "dependencies": DIGEST, "time_ns": STAMP, "nonce": p.pattern("[a-f0-9]{24}"),
           "slots": p.integer(2, p.game_scene.SLOTS)}
TRANSIT = {"token": DIGEST, "after": DIGEST, "revision": DIGEST,
           "snapshot": p.pattern(p.SNAPSHOT), "time_ns": STAMP}


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, ensure_ascii=True).encode("ascii")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def summary(patch, panel=False):
    def explain(op):
        kind = op["op"]
        fields = ", ".join(f"{k} {json.dumps(op[k])}" for k in sorted(op) if k not in ("op", "id"))
        return kind + (f" #{op['id']}" if "id" in op else "") + (" " + fields if fields else "")
    operations = patch["operations"]
    parts = [explain(op) for op in operations]
    brief = " / ".join(parts)
    if panel:
        count = len(operations)
        text = f"{count} action{'s' if count > 1 else ''} / {brief}"
        p.check(len(text) <= 32768, "Action list too long to display.")
        return text
    if len(brief) <= 160:
        return brief
    return f"{len(operations)} actions. Inspect full patch. First action is {parts[0]}"


def describe(token, patch):
    return {"token": token, "author": patch["author"], "task": patch["task"],
            "time_ns": patch["time_ns"], "summary": summary(patch)[:160],
            "base_revision": patch["revision"], "count": len(patch["operations"]),
            "camera": patch["camera"], **({"scene": patch["file"]} if "file" in patch else {})}


def facing(project, patch):
    """Open the level that a proposal was written for. It keeps its file when levels change places."""
    if "file" in patch or len(project.levels) > 1:
        file = patch.get("file", project.files()[0])
        p.check(file in project.files(), f"The level of this proposal, {file}, is not in the game any more. Reject it.")
        project.open(project.files().index(file) + 1)
    return project


def finish(board, token, decision, revision, snapshot=None, stamp=None):
    patch = board["pending"].pop(token)
    entry = {"decision": decision, "token": token, "author": patch["author"], "task": patch["task"],
             "summary": summary(patch)[:160], "time_ns": stamp or time.time_ns(), "revision": revision}
    if snapshot:
        entry["snapshot"] = snapshot
    board["recent"] = [entry, *board["recent"][:RETAIN-1]]
    board["applying"] = None


def load(current):
    """Read a bounded, strictly typed sidecar under the project lock.

    An interrupted approval can leave its intent on disk. If no swap
    happened, keep the original proposal. If it did happen, retire the
    proposal so an insert can never be replayed twice. When an independent
    writer has intervened, preserve the snapshot and mark it uncertain.
    Recovery is in memory until the next team transaction.
    """
    path = current.root / BOARD
    if not os.path.lexists(path):
        return {"schema": 1, "pending": {}, "recent": [], "applying": None}
    data = json.loads(p.read(path, MAX_BYTES).decode("ascii"), object_pairs_hook=p.unique)
    p.check(isinstance(data, dict) and set(data) == {"schema", "pending", "recent", "applying"}
            and type(data["schema"]) is int and data["schema"] == 1
            and isinstance(data["pending"], dict) and len(data["pending"]) <= CAPACITY
            and isinstance(data["recent"], list) and len(data["recent"]) <= RETAIN,
            "Invalid or oversized team queue. Inspect the project sidecar.")
    for token, patch in data["pending"].items():
        p.check(isinstance(patch, dict) and digest(encode(patch)) == token
                and set(patch) - {"file"} == {*PENDING, "scene", "camera"}
                and isinstance(patch.get("file", ""), str), "Proposal data changed.")
        p.validate({k: patch[k] for k in PENDING}, p.obj(PENDING, *PENDING))
        p.validate(patch["camera"], p.obj(p.CAMERA, "shot"))
        text = patch["scene"]
        p.check(isinstance(text, str) and len(text) <= p.GAME_LIMIT, "Invalid proposal scene.")
        p.Scene.parse(text.encode("ascii"), patch["slots"])
    for event in data["recent"]:
        p.validate(event, p.obj(RECORD, *(RECORD.keys() - {"snapshot"})))
    journal = data["applying"]
    if journal is not None:
        p.validate(journal, p.obj(TRANSIT, *TRANSIT))
        token = journal["token"]
        p.check(token in data["pending"], "Missing proposal during recovery.")
        if current.revision == journal["revision"]:
            data["applying"] = None
        else:
            now = [digest(raw) for raw, file in zip(current.raws, current.files()) if file == data["pending"][token].get("file", file)]
            state = "approved" if journal["after"] in now else "uncertain"
            finish(data, token, state, current.revision, journal["snapshot"], journal["time_ns"])
    return data


def save(root, board):
    """Atomically replace only a valid board while holding the project lock."""
    raw = encode(board)
    p.check(len(raw) <= MAX_BYTES, "Team queue exceeds its file budget.")
    path = root / BOARD
    with tempfile.TemporaryDirectory(dir=root, prefix=".mcp-queue-") as scratch:
        temp = Path(scratch) / "queue"
        p.write_new(temp, raw)
        if os.path.lexists(path):
            p.regular(path, MAX_BYTES)
            os.replace(temp, path)
        else:
            p.publish(temp, path)


def pending(board):
    patches = sorted(board["pending"].items(), key=lambda t: (t[1]["time_ns"], t[0]), reverse=True)
    return [describe(token, patch) for token, patch in patches]


def lookup(board, token):
    p.check(token in board["pending"], "Proposal already decided or missing. Refresh the queue.")
    return board["pending"][token]


def make_patch(current, staged, args):
    p.check(any(c.isalnum() for c in args["task"]), "Describe your task in a few words.")
    # Grid Vista stays fixed at the origin across edits. Supplying a focus
    # ID opts into a selection-relative view for work elsewhere in the scene.
    fixed_grid = current.doc.get("world") == "grid" and "focus_id" not in args
    camera = {"shot": "vista" if fixed_grid or not current.scene.instances else "wide",
              **{k: args[k] for k in p.CAMERA if k in args}}
    p.check("focus_id" not in camera or any(row["id"] == camera["focus_id"] for row in current.scene.instances),
            "Focus on a placement present both before and after the change.")
    return {"author": args["author"], "task": args["task"], "revision": current.revision,
            "dependencies": p.dependencies(staged), "slots": len(staged.slots),
            "scene": current.raw.decode("ascii"), **({"file": current.files()[current.level - 1]} if len(current.levels) > 1 else {}),
            "operations": args["operations"], "camera": camera,
            "time_ns": time.time_ns(), "nonce": secrets.token_hex(12)}


def prepare(sdk, current, staged, patch, difference=False, submitting=False):
    camera = {**patch["camera"], "lit": True}
    operations = patch["operations"]
    base = p.Scene.parse(patch["scene"].encode("ascii"), patch["slots"])
    if not submitting:
        _, operations = p.rebase(current, staged, (patch, base, patch["camera"], None), operations)
    else:
        # A queued edit must not depend on guesses about newly allocated IDs.
        issues = p.review.conflicts(base, current.scene, operations, False)
        p.check(not issues, "Only edit IDs present in the base scene. Include new values in add. "
                            "In component, rule and shot fields use -1 for the first placement this proposal adds.")
    before = None
    if difference:
        with p.lock(current.root.parent, True):
            before = p.render(sdk, staged, camera)
        capture = staged.root.parent / "capture.png"
        if capture.exists():
            capture.unlink()
    added = staged.scene.apply(operations, len(staged.slots))
    worlds = p.world_module()
    worlds.check_scenery(staged, worlds.scenery_refs(current.scene.game))
    staged.path.write_bytes(staged.scene.encode())
    candidate = p.Project(staged.root).open(staged.level)
    if "prefabs" in candidate.doc:
        p.prefab_module().guard(sdk, current, candidate)
    changes = p.review.scene_delta(current.scene, candidate.scene)
    p.check(any(changes.values()), "No changes remain. Revise or reject this proposal.")
    with p.lock(current.root.parent, True):
        image = p.render(sdk, candidate, camera)
    data = {"operations": patch["operations"], "state": "ready" if current.revision == patch["revision"] else "rebased",
            "added_ids": added, "changes": changes}
    if before is not None:
        data["difference"], image = p.review.compare(before, image, 8, 0, True)
    return candidate, data, image


def tool(sdk, root, name, args):
    submit = name == "project_propose"
    with p.lock(root):
        current = p.Project(root).expect(args.get("revision"))
        board = load(current)
        result = {"project": root.name, "revision": current.revision}
        if name == "project_proposals":
            return {**result, "pending": pending(board), "recent": board["recent"],
                    "capacity": CAPACITY}, None
        if submit:
            p.check(len(board["pending"]) < CAPACITY, "Team queue full. Review pending changes.")
            p.opened(current, name, args)
        else:
            token = args["token"]
            patch = lookup(board, token)
            facing(current, patch)
        if len(current.levels) > 1:
            result["level"] = current.level
    with p.scratch(root.parent) as tmp:
        with p.lock(root):
            p.Project(root).expect(current.revision)
            current.stage(Path(tmp) / "scene")
        staged = p.Project(Path(tmp) / "scene").open(current.level)
        if submit:
            patch = make_patch(current, staged, args)
            # A large batch of ID lists must still fit the native review panel.
            summary(patch, panel=True)
            token = digest(encode(patch))
        _, delta, image = prepare(sdk, current, staged, patch, args.get("difference"), submit)
        with p.lock(root, submit):
            latest = p.Project(root).expect(current.revision)
            board = load(latest)
            if submit:
                p.check(len(board["pending"]) < CAPACITY, "Team queue full. Review pending changes.")
                board["pending"][token] = patch
                save(root, board)
            else:
                lookup(board, token)
        return {**result, **describe(token, patch), **delta}, image if args.get("include_image", True) else None


def check_panel_drafts(project, open_level):
    """Recheck the open and proposed scenes with the final project lock held."""
    files = project.files()
    p.check(1 <= open_level <= len(files), "The open level changed. Close and reload before approving.")
    for level in dict.fromkeys((open_level, project.level)):
        # Match draft_name in recovery.blood. A draft belongs to the scene
        # path, even if a different level moved to its previous position.
        name = ".parallax-draft"
        if len(files) > 1:
            name += "-" + str(zlib.crc32(files[level - 1].encode("utf-8")))
        try:
            (project.root / name).lstat()
        except FileNotFoundError:
            continue
        # Never inspect, replace or unlink the creator's file, including a
        # broken symlink. Refresh still offers Reject on the pending proposal.
        raise ValueError(f"Level {level} has a draft. Recover it or move {name} aside.")


def decide(sdk, root, token, revision, approve, *, structured=False, panel_level=None):
    def report(text, result_revision, snapshot=None):
        if not structured:
            return text
        return {"project": root.name, "token": token, "revision": result_revision,
                "decision": "approved" if approve else "rejected", "snapshot": snapshot, "message": text}

    p.validate({"token": token, "revision": revision},
               p.obj({"token": DIGEST, "revision": DIGEST}, "token", "revision"))
    with p.lock(root, not approve):
        current = p.Project(root).expect(revision)
        board = load(current)
        patch = lookup(board, token)
        if not approve:
            finish(board, token, "rejected", revision)
            save(root, board)
            return report("Rejected proposal. Saved scene unchanged.", revision)
        facing(current, patch)
    with p.scratch(root.parent) as tmp:
        with p.lock(root):
            p.Project(root).expect(revision)
            current.stage(Path(tmp) / "scene")
        candidate, _, _ = prepare(sdk, current, p.Project(Path(tmp) / "scene").open(current.level), patch)
        with p.lock(root, True):
            latest = p.Project(root).expect(revision).open(current.level)
            board = load(latest)
            lookup(board, token)
            if panel_level is not None:
                check_panel_drafts(latest, panel_level)
            p.storage(root / ".mcp-history", available=True)
            checkpoint = p.snapshot_name(latest, ".pxs")
            board["applying"] = {"token": token, "revision": revision, "time_ns": time.time_ns(),
                                 "snapshot": checkpoint, "after": digest(candidate.raw)}
            save(root, board)
            p.commit(latest, candidate, False, token=checkpoint)
            result_revision = p.Project(root).revision
            finish(board, token, "approved", result_revision, checkpoint)
            try:
                save(root, board)
            except (OSError, ValueError):
                return report("Applied. Reload the scene and refresh the journal.", result_revision, checkpoint)
    return report("Approved proposal and saved a recovery snapshot.", result_revision, checkpoint)


def show(sdk, root, index, want_image, difference=False, panel=False):
    p.check(0 <= index < CAPACITY, "Invalid proposal index.")
    with p.lock(root):
        current = p.Project(root)
        entries = pending(load(current))
        if not entries:
            return ["OK", 0, 0, "-", current.revision, "-", "-", "-", "empty"], None
        index = min(index, len(entries) - 1)
        entry = entries[index]
    token = entry["token"]
    image = None
    text = entry["summary"]
    try:
        data, image = tool(sdk, root, "project_review",
                           {"token": token, "revision": current.revision, "include_image": want_image,
                            "difference": difference})
        status = data["state"]
        if panel:
            text = summary(data, panel=True)
    except p.Conflict as exc:
        if exc.details["error"] == "stale_revision":
            raise
        issue = exc.details["conflicts"][0]
        field = issue.get("field") or issue.get("reason", "conflicting edit")
        ident = f"#{issue['id']} " if "id" in issue else ""
        text = f"Conflict on {ident}{field}. Reject or ask the agent to revise."
        status = "conflict"
    except ValueError as exc:
        text = str(exc)[:160]
        status = "conflict"
    return ["OK", index, len(entries), token, current.revision, entry["author"],
            entry["task"], text, status], image


def command(argv):
    p.check(os.name == "posix", "Team review requires POSIX directory locking.")
    p.check(len(argv) >= 3, "Use ROOT show INDEX [--image|--difference|--panel] or ROOT approve|reject TOKEN REVISION.")
    p.connect(Path(__file__).resolve().parents[1])
    root = Path(argv[0])
    p.check(root.is_absolute() and root != root.parent, "Expected an absolute project path.")
    sdk = Path(__file__).resolve().parents[1]
    if argv[1] == "inspect" and len(argv) == 3:
        with p.lock(root):
            patch = lookup(load(p.Project(root)), argv[2])
            return ["OK", patch["author"], patch["task"]], encode(
                {k: patch[k] for k in ("revision", "camera", "operations")}) + b"\n"
    if argv[1] == "show" and argv[3:] in ([], ["--image"], ["--difference"], ["--panel"]):
        return show(sdk, root, int(argv[2]), len(argv) == 4,
                    argv[-1] in ("--difference", "--panel"), argv[-1] == "--panel")
    if len(argv) == 6 and argv[1] == "approve" and argv[4] == "--panel":
        return ["OK", decide(sdk, root, argv[2], argv[3], True, panel_level=int(argv[5]))], None
    p.check(len(argv) == 4 and argv[1] in ("approve", "reject"), "Unexpected review command.")
    return ["OK", decide(sdk, root, argv[2], argv[3], argv[1] == "approve")], None


def reply(fields, image=None, panel=False):
    header = "\t".join(re.sub("[^ -~]", "?", str(v))[:32768 if panel and i == 7 else 160]
                       for i, v in enumerate(fields))
    sys.stdout.buffer.write(header.encode("ascii") + b"\n")
    if image:
        sys.stdout.buffer.write(image)


if __name__ == "__main__":
    try:
        reply(*command(sys.argv[1:]), panel=sys.argv[-1] == "--panel")
    except (ValueError, RecursionError, OSError, subprocess.TimeoutExpired) as error:
        reason = ("Check project files, permissions and local SDK." if isinstance(error, OSError)
                  else "Review render timed out." if isinstance(error, subprocess.TimeoutExpired)
                  else str(error))
        reply(["ERROR", reason])
        sys.exit(1)
