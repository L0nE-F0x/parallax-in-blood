"""One optional, revision-bound recording beside a followed Studio project."""
import hashlib
import json
import os
import secrets

if __package__:
    from . import project_mcp as pm
else:
    import project_mcp as pm


FILE = ".parallax-review.json"
DISMISSED = ".parallax-dismissed"
LIMIT = 2 << 20


class Changed(pm.Conflict):
    def __init__(self, revision, slot):
        self.details = {"error": "invitation_changed", "revision": revision, "agent_review": slot}
        ValueError.__init__(self, "Studio invitation changed. Inspect agent_review.token and pass it as replace to supersede that moment.")


def state(root):
    """Read no client-supplied content into discovery. The token covers the entire recording."""
    path = root / FILE
    if not os.path.lexists(path):
        return {}
    token = hashlib.sha256(pm.read(path, LIMIT)).hexdigest()
    seen = root / DISMISSED
    dismissed = os.path.lexists(seen) and pm.read(seen, 64) == token.encode()
    return {"token": token, "dismissed": dismissed}


def summary(root):
    try:
        slot = state(root)
        return {"agent_review": slot} if slot else {}
    except (ValueError, OSError):
        # A damaged invitation must never prevent inspecting or repairing a project.
        return {"agent_review": {"error": "Unreadable Studio recording or dismissal. Check for linked or oversized files."}}


def detail(row):
    """Only integers from the verified tick. Studio resolves names on its own saved scene."""
    for event in row["events"]:
        if event.get("event") == "hit" and event.get("damage", 0) > 0:
            return dict(kind="hit", subject=event.get("id", 0), before=event["health_before"], after=event["health_after"])
    trail = row.get("trail", {})
    if trail.get("kind") == "door":
        return dict(kind="door", subject=trail["id"], before=trail["ready"], after=trail["linked"])
    for contact in row["contacts"]:
        if contact.get("role") == "goal" and type(contact.get("goal_open")) is bool:
            goal = row["objective"]
            return dict(kind="open" if contact["goal_open"] else "closed", subject=contact["id"],
                        before=goal.get("collected", 0), after=goal.get("total", 0))
    return dict(kind="player", subject=row["player"]["id"], before=row["health"], after=row["health"])


def show(sdk, root, args, folder):
    """Stage under a read lock, replay off lock, commit only if both generations still match."""
    game = pm.game_module()
    stage = folder / root.name
    with pm.lock(root):
        project = pm.Project(root).expect(args["revision"])
        several = pm.history_plan(project, args["plan"])
        pm.check(("tick" in args) != several, "Include tick with steps. Omit tick with levels for Compare play.")
        project.stage(stage)
    controls = dict(plan=args["plan"], seed=args.get("seed", 1), include_image=False)
    if not several:
        controls["inspect"] = {"from": args["tick"]}
    run, _ = game.replay(sdk, pm.Project(stage), controls, folder)
    pm.check(args.get("digest", run["digest"]) == run["digest"],
             "Recording digest differs. Replay this saved revision and seed before sharing.")
    report = dict(revision=project.revision, seed=run["seed"], digest=run["digest"])
    if several:
        report.update(kind="history", level=len(run["levels"]), ticks=run["ticks"])
    else:
        row = run["inspect"]["rows"][0]
        report.update(tick=args["tick"], frame=row["digest"], **detail(row))
    data = json.dumps(dict(studio_review=2 if several else 1, **report, plan=args["plan"], previous=args.get("replace", "")),
                      sort_keys=True, separators=(",", ":")).encode("ascii")
    pm.check(len(data) <= LIMIT, "Studio recording exceeds 2 MiB. Join consecutive identical inputs.")
    token = hashlib.sha256(data).hexdigest()
    with pm.lock(root, True):
        pm.Project(root).expect(project.revision)
        old = state(root)
        if old.get("token") == token:
            return dict(project=root.name, **report, **old, repeated=True)
        if old.get("token") != args.get("replace"):
            raise Changed(project.revision, old)
        path = root / (".review-" + secrets.token_hex(16))
        try:
            pm.write_new(path, data)
            try:
                os.replace(path, root / FILE)
            finally:
                path.unlink(missing_ok=True)
        except OSError:
            raise ValueError("Cannot save the invitation. Check write access and space. The prior recording remains.") from None
    return dict(project=root.name, **report, token=token, dismissed=False, repeated=False)
