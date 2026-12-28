"""Confined, revision-checked scene editing for local stdio clients.

Only the SDK supplies executables. An edit validates a private data-only copy
in the actual player and swaps one file under the project directory lock.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import heapq
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time

if __package__:
    from .player import publish
    from . import project_review as review
else:
    from player import publish
    import project_review as review


def obj(properties, *required):
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


def integer(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def choice(*values):
    return {"type": "string", "enum": list(values)}


def pattern(expr):
    return {"type": "string", "pattern": f"^{expr}$"}


NAME = r"[A-Za-z][A-Za-z0-9_-]{0,126}"
SNAPSHOT = r"[0-9]{19}-[a-f0-9]{12}\.(?:pxs|json)"
BASELINE = r"[0-9]{19}-[a-f0-9]{64}\.pxb"
KEYS = ["model", "second", *(f"asset{i}" for i in range(2, 8))]
SLOT = integer(0, 7)
IDENTIFIER = integer(1, 2147483646)
LOCATION = {"x": integer(-1850, 1850), "z": integer(-1850, 1850),
            "height": integer(1, 100), "yaw": integer(0, 359), "slot": SLOT}
LIGHT = {"exposure": integer(-20, 20), "sun": integer(0, 10), "cover": integer(0, 10)}
MATERIAL = {"roughness": integer(-1, 10), "metallic": integer(-1, 10)}
OPS = {
    "add": obj({"op": choice("add"), **LOCATION}, "op", "x", "z", "height", "yaw"),
    "edit": obj({"op": choice("edit"), "id": IDENTIFIER, **LOCATION}, "op", "id"),
    "remove": obj({"op": choice("remove"), "id": IDENTIFIER}, "op", "id"),
    "light": obj({"op": choice("light"), **LIGHT}, "op"),
    "material": obj({"op": choice("material"), "slot": SLOT, **MATERIAL}, "op", "slot"),
}
PROJECT = {"project": pattern(NAME)}
WRITE = {**PROJECT, "revision": pattern("[a-f0-9]{64}")}
BOOL = {"type": "boolean"}
CAMERA = {"shot": choice("hero", "wide", "plan", "vista", "play"), "focus_id": IDENTIFIER,
          "weather": integer(0, 100), "safe_fx": BOOL}
PATCH = {**WRITE, **CAMERA, "dry_run": BOOL, "include_image": BOOL}
WORLD_SEEDS = {"grid": 0, "aster": 42, "rime": 731, "ember": 1804}
CREATE = {"template": choice("blank", "harbor", "circuit", "salvage", "tempest"), "world": choice(*WORLD_SEEDS),
          "look": choice("classic", "cinematic")}
ASSET = choice("lighthouse", "lookout", "rowboat", "forge_station", "forge_lookout",
               "forge_beacon", "forge_rowboat", "forge_cottage", "forge_chandlery", "forge_boathouse", "forge_lamp")
OPERATIONS = {"type": "array", "minItems": 1, "maxItems": 128, "items": {"oneOf": list(OPS.values())}}
TEMPEST = ("keeper", "coil", "glass", "bench", "beacon")
PLAYABLE = ("circuit", "salvage", "tempest")
TEAM_LABEL = {"author": pattern("[A-Za-z0-9][ A-Za-z0-9_./-]{0,39}"),
              "task": pattern("[!-~][ -~]{0,89}")}
TEAM_TOOLS = {
    "project_propose": ("Render and queue an attributed scene change for human review. "
                        "Uses the inspected revision, leaves the live scene untouched. "
                        "Provide an author and a short task. Returns a proposal token.",
                        obj({**WRITE, **TEAM_LABEL, **CAMERA, "operations": OPERATIONS, "include_image": BOOL},
                            "project", "revision", "author", "task", "operations")),
    "project_proposals": ("List pending agent proposals and recent review decisions in this project.",
                          obj(PROJECT, "project")),
    "project_review": ("Rebase a queued proposal and return its field changes and native preview. "
                       "Set difference for a previous/current/heatmap strip. Never applies the changes.",
                       obj({**WRITE, "token": WRITE["revision"], "difference": BOOL, "include_image": BOOL},
                           "project", "token")),
}
TOOLS = {
    **TEAM_TOOLS,
    "project_query": ("Find placements by gameplay role, model path fragment or slot. "
                      "Pass x, z and radius together, or near_id and radius for a metric neighborhood.",
                      obj({**WRITE, "role": choice("scenery", "gate", "depot", "pod", *TEMPEST),
                           "model": pattern("[A-Za-z0-9_./ -]{1,100}"), "slot": SLOT,
                           "x": LOCATION["x"], "z": LOCATION["z"], "near_id": IDENTIFIER,
                           "radius": integer(0, 5500), "limit": integer(1, 128)}, "project")),
    "project_profile": ("Benchmark a pinned fixed camera in the local player after 24 warm-up draws. "
                        "Optional operations are private. Reports frame percentiles, hitches and GPU timings.",
                        obj({**WRITE, **CAMERA, "operations": OPERATIONS, "frames": integer(30, 600),
                             "size": choice("800x450", "1280x720", "1600x900", "1920x1080"),
                             "quality": choice("low", "balanced", "high"), "budget_ms": integer(1, 100)},
                            "project", "revision")),
    "project_list": ("List project names in the configured library. Page with after.",
                     obj({"after": pattern(NAME)})),
    "project_create": ("Create a blank grid with cube, wall, pillar, ramp and slab assets. Only blank accepts grid. "
                       "Choose an island explicitly for a blank coast. Samples default to Aster except Tempest on Rime. "
                       "Salvage only accepts an optional integer cargo mass from 1 to 5 (default 2).",
                       obj({**PROJECT, **CREATE, "mass": integer(1, 5), "include_image": BOOL}, "project")),
    "project_inspect": ("Read the revision, stable placement IDs, active model slots and settings.",
                        obj(PROJECT, "project")),
    "project_sites": ("Sample terrain in a 9 by 9 grid. Use dry centers and low relief for placements. "
                      "Coordinates, height, local relief and grid step are in metres.",
                      obj({**WRITE, "x": LOCATION["x"], "z": LOCATION["z"], "step": integer(1, 100)},
                          "project", "x", "z", "step")),
    "project_audit_site": ("Check a placement footprint and local +Z approach against terrain and other models. "
                           "Defaults to length 8 and width 2 metres. Optional operations are private. "
                           "Use the next_id from inspect to audit a proposed addition.",
                           obj({**WRITE, "id": IDENTIFIER, "length": integer(1, 48),
                                "width": integer(1, 20), "operations": OPERATIONS}, "project", "id")),
    "project_patch": (
        "Apply ordered operations atomically at the inspected revision. Metres, yaw in degrees, "
        "material tenths (-1 inherits GLB). dry_run renders without saving. include_image returns PNG.",
        obj({**PATCH, "operations": OPERATIONS}, "project", "revision", "operations")),
    "project_baseline": ("Freeze the approved scene and actual native render for later comparison "
                         "and three-way merge. Defaults to the vista camera.",
                         obj({**WRITE, **CAMERA, "include_image": BOOL}, "project", "revision")),
    "project_compare": ("Compare a saved baseline against the current scene or proposed operations. "
                        "Report RGB deltas, stable-ID changes and an optional inline difference strip.",
                        obj({**WRITE, "baseline": pattern(BASELINE), "operations": OPERATIONS,
                             "tolerance": integer(0, 255), "max_changed_pixels": integer(0, 360000),
                             "include_image": BOOL}, "project", "baseline")),
    "project_merge": ("Rebase a patch authored at baseline onto the latest inspected revision. "
                      "Conflicts abort the whole patch. Use dry_run to preview before writing.",
                      obj({**PATCH, "baseline": pattern(BASELINE), "operations": OPERATIONS},
                          "project", "baseline", "revision", "operations")),
    "project_diagnose": ("Check project structure, layout and native rendering, optionally with proposed "
                         "operations. Returns actionable issues without saving.",
                         obj({**WRITE, "operations": OPERATIONS}, "project")),
    "project_preview": ("Render a PNG inline, optionally focused on a stable ID or pinned to a revision.",
                        obj({**WRITE, **CAMERA}, "project")),
    "project_playtest": ("Play Circuit, Salvage or Tempest with the built-in QA pilot. Optional operations are private. Returns score, ticks at 120 Hz "
                         "and the finish image on success. A timeout is inconclusive.",
                         obj({**WRITE, "operations": OPERATIONS}, "project")),
    "project_add_asset": ("Append a bundled or Forge model as a new slot. Patch placements separately.",
                          obj({**WRITE, "asset": ASSET, "seed": integer(0, 2147483647),
                               "stories": integer(1, 5), "bays": integer(1, 4), "dry_run": BOOL},
                              "project", "revision", "asset")),
    "project_history": ("List 64 recovery snapshots, newest first. Set baselines for review tokens.",
                        obj({**PROJECT, "baselines": BOOL, "before": pattern(f"(?:{SNAPSHOT}|{BASELINE})")},
                            "project")),
    "project_revert": ("Restore a snapshot's scene or asset bindings as a new validated change.",
                       obj({**PATCH, "snapshot": pattern(SNAPSHOT)}, "project", "revision", "snapshot")),
    "project_export": ("Create a fresh verified local player from the specified revision. No scripts.",
                       obj(WRITE, "project", "revision")),
}
READ_ONLY = {"project_query", "project_profile", "project_review", "project_proposals", "project_list", "project_inspect", "project_history", "project_preview",
             "project_sites", "project_audit_site", "project_playtest", "project_compare", "project_diagnose"}
MANIFEST_LIMIT, SCENE_LIMIT, MODEL_LIMIT = 65536, 16384, 128 << 20
EXT = ".exe" if os.name == "nt" else ""


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(data, spec):
    check(isinstance(data, dict) and spec["properties"].keys() >= data.keys() >= set(spec["required"]),
          "Missing or unknown fields. See tools/list.")
    for key, v in data.items():
        rule = spec["properties"][key]
        if rule["type"] == "integer":
            check(type(v) is int and rule["minimum"] <= v <= rule["maximum"],
                  f"{key} must be an integer in [{rule['minimum']}, {rule['maximum']}].")
        elif rule["type"] == "boolean":
            check(type(v) is bool, f"{key} must be a boolean.")
        elif rule["type"] == "string":
            check(isinstance(v, str) and ("enum" not in rule or v in rule["enum"])
                  and ("pattern" not in rule or re.fullmatch(rule["pattern"], v)), f"Invalid {key}.")
        else:
            check(isinstance(v, list) and rule["minItems"] <= len(v) <= rule["maxItems"],
                  "Supply 1 to 128 operations.")
            for op in v:
                kind = op.get("op") if isinstance(op, dict) else None
                check(isinstance(kind, str) and kind in OPS, "Unknown operation.")
                validate(op, OPS[kind])
                if kind in ("edit", "material", "light"):
                    check(op.keys() - set(OPS[kind]["required"]), f"{kind} needs a changed field.")


def numbers(line, columns):
    values = line.split(" ")
    check(len(values) == len(columns) and all(re.fullmatch(r"-?[0-9]{1,10}", v) for v in values),
          "Malformed scene row.")
    result = dict(zip(columns, map(int, values)))
    validate(result, obj(columns))
    return result


@dataclass
class Scene:
    light: dict
    materials: list
    instances: list
    next_id: int

    @classmethod
    def parse(cls, raw, slots):
        lines = raw.decode("ascii").strip().splitlines()
        check(len(lines) >= 2 and re.fullmatch(r"PARALLAX [1-4]", lines[0]), "Unsupported scene.")
        version = int(lines[0][-1])
        count = len(lines) - 2
        check(count <= (128 if version == 4 else 16) and (version != 2 or count), "Invalid scene size.")
        fields = LIGHT.copy()
        if version == 4:
            fields["next_id"] = integer(1, 2147483647)
        for slot in range({1: 0, 2: 0, 3: 2, 4: 8}[version]):
            fields.update({f"{k}{slot}": r for k, r in MATERIAL.items()})
        header = numbers(lines[1], fields)
        light = {k: header[k] for k in LIGHT}
        materials = [{k: header.get(f"{k}{i}", -1) for k in MATERIAL} for i in range(8)]
        next_id = header.get("next_id", count + 1)
        fields = LOCATION.copy()
        if version == 1:
            del fields["slot"]
        else:
            fields["slot"] = integer(0, slots - 1 if version == 4 else 1)
        if version == 4:
            fields["id"] = integer(1, next_id - 1)
        instances = []
        for i, row in enumerate(lines[2:], 1):
            item = numbers(row, fields)
            item.setdefault("id", i)
            item.setdefault("slot", 0)
            instances.append(item)
        check(len({p["id"] for p in instances}) == count, "Duplicate placement ID.")
        return cls(light, materials, instances, next_id)

    def encode(self):
        header = [self.light[k] for k in LIGHT] + [self.next_id]
        for material in self.materials:
            header.extend(material[k] for k in MATERIAL)
        lines = ["PARALLAX 4", " ".join(map(str, header))]
        lines.extend(" ".join(str(p[k]) for k in (*LOCATION, "id")) for p in self.instances)
        return ("\n".join(lines) + "\n").encode("ascii")

    def apply(self, operations, slots):
        added = []
        for op in operations:
            kind = op["op"]
            check(op.get("slot", 0) < slots, "Use an active asset slot.")
            if kind == "light":
                self.light.update({k: op[k] for k in LIGHT if k in op})
            elif kind == "material":
                self.materials[op["slot"]].update({k: op[k] for k in MATERIAL if k in op})
            elif kind == "add":
                check(len(self.instances) < 128 and self.next_id < 2147483647,
                      "Placement count or ID limit reached.")
                self.instances.append({"id": self.next_id, **{k: op.get(k, 0) for k in LOCATION}})
                added.append(self.next_id)
                self.next_id += 1
            else:
                item = next((p for p in self.instances if p["id"] == op["id"]), None)
                check(item is not None, f"Unknown placement ID {op['id']}.")
                if kind == "remove":
                    self.instances.remove(item)
                else:
                    item.update({k: op[k] for k in LOCATION if k in op})
        return added


def directory(path):
    check(stat.S_ISDIR(path.lstat().st_mode) and path.resolve(strict=True) == path,
          "Use a real local directory without links.")
    return path


def opener_nofollow(path, flags):
    return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)


def regular(path, limit):
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit,
          "Missing, linked or oversized file.")
    return info


def resource(root, name, suffix):
    check(isinstance(name, str) and len(name) <= 1024 and name.endswith(suffix)
          and not re.search(r"[\\:\x00-\x1f\x7f]", name), "Invalid resource path.")
    parts = name.split("/")
    check(all(p and not p.startswith(".") and not p.endswith((" ", ".")) for p in parts),
          "Unsafe resource component.")
    for part in parts[:-1]:
        root = directory(root / part)
    return root / parts[-1]


@contextmanager
def lock(path, write=False):
    import fcntl
    fd = os.open(directory(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        check(os.path.samestat(os.fstat(fd), path.lstat()), "Project moved while waiting for lock.")
        yield
    finally:
        os.close(fd)


def read(path, limit):
    info = regular(path, limit)
    with open(path, "rb", opener=opener_nofollow) as f:
        check(os.path.samestat(info, os.fstat(f.fileno())), "File changed while opening.")
        raw = f.read(limit + 1)
    check(len(raw) == info.st_size, "File changed while reading.")
    return raw


def unique(fields):
    check(len(dict(fields)) == len(fields), "Duplicate manifest key.")
    return dict(fields)


def manifest(raw):
    check(len(raw) <= MANIFEST_LIMIT, "Manifest too large.")
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    check(isinstance(doc, dict) and type(doc.get("schema")) is int and doc["schema"] == 1
          and doc.get("engine_version") == "0.1.0" and doc.get("blood_toolchain") == "0.0.24",
          "Expected schema 1 and engine 0.1.0 / Blood 0.0.24.")
    name = doc.get("project")
    check(isinstance(name, str) and name.strip() and len(name.encode("utf-8")) <= 128
          and not any(ord(c) < 32 for c in name), "Invalid project name.")
    for key in ("world", "look"):
        if key in doc:
            validate({key: doc[key]}, obj(CREATE))
    check(doc.get("play", "free") in ("free", *PLAYABLE), "Invalid project play mode.")
    check(doc.get("world") != "grid" or doc.get("play", "free") == "free", "The grid requires free play.")
    if doc.get("play") == "tempest":
        roles = doc.get("tempest")
        check(isinstance(roles, dict) and set(roles) == set(TEMPEST)
              and all(type(i) is int and 1 <= i <= 2147483646 for i in roles.values())
              and len(set(roles.values())) == len(TEMPEST),
              "Tempest requires distinct stable IDs for keeper, coil, glass, bench and beacon.")
    if doc.get("play") == "salvage":
        data = doc.get("salvage")
        check(isinstance(data, dict) and set(data) == {"depot", "pods", "mass"}
              and isinstance(data["pods"], list) and 1 <= len(data["pods"]) <= 8
              and type(data["mass"]) is int and 1 <= data["mass"] <= 5,
              "Salvage needs a depot, 1 to 8 pods and integer mass 1 to 5.")
        ids = [data["depot"], *data["pods"]]
        check(all(type(i) is int and 1 <= i <= 2147483646 for i in ids) and len(set(ids)) == len(ids),
              "Use distinct positive Salvage placement IDs.")
    keys = [key for key in doc if key in KEYS or re.fullmatch(r"asset[0-9]+", key)]
    check(len(keys) >= 2 and set(keys) == set(KEYS[:len(keys)]), "Use 2 to 8 contiguous model slots.")
    return doc, [doc[k] for k in KEYS[:len(keys)]]


class Conflict(ValueError):
    def __init__(self, revision, issues=None):
        if issues:
            self.details = {"error": "merge_conflict", "revision": revision,
                            "conflicts": issues[:64], "more": len(issues) > 64}
            super().__init__("Merge conflicts. Inspect the conflicting fields before retrying.")
            return
        self.details = {"error": "stale_revision", "revision": revision}
        super().__init__(f"Stale revision. Inspect again and rebase. Current revision {revision}.")


class Project:
    def __init__(self, root):
        self.root = root
        self.meta = read(root / "parallax.json", MANIFEST_LIMIT)
        self.doc, self.slots = manifest(self.meta)
        self.path = resource(root, self.doc.get("scene"), ".pxs")
        self.raw = read(self.path, SCENE_LIMIT)
        self.scene = Scene.parse(self.raw, len(self.slots))
        check(self.doc.get("play") != "circuit" or len(self.scene.instances) >= 2,
              "A circuit needs at least two placements.")
        if self.doc.get("play") == "tempest":
            ids = {item["id"] for item in self.scene.instances}
            for role, ident in self.doc["tempest"].items():
                check(ident in ids, f"Tempest {role} ID {ident} is missing.")
        if self.doc.get("play") == "salvage":
            by_id = {item["id"]: item for item in self.scene.instances}
            data = self.doc["salvage"]
            depot = by_id.get(data["depot"])
            check(depot is not None, f"Salvage depot ID {data['depot']} is missing.")
            for ident in data["pods"]:
                pod = by_id.get(ident)
                check(pod is not None, f"Salvage pod ID {ident} is missing.")
                check((pod["x"] - depot["x"])**2 + (pod["z"] - depot["z"])**2 >= 144,
                      f"Salvage pod ID {ident} must be at least 12 m from the depot.")
        # File generations distinguish an undo back to identical bytes from
        # the original revision. Changes to scripts and builds are irrelevant.
        digest = hashlib.sha256(self.meta + b"\0" + self.raw)
        for path in (root / "parallax.json", self.path, *self.models()):
            st = path.lstat()
            digest.update(repr((st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns)).encode())
        self.revision = digest.hexdigest()

    def models(self):
        for name in self.slots:
            path = resource(self.root, name, ".glb")
            size = regular(path, MODEL_LIMIT).st_size
            with open(path, "rb", opener=opener_nofollow) as f:
                check(f.read(12) == struct.pack("<4sII", b"glTF", 2, size), "Invalid GLB header.")
            yield path

    def expect(self, expected):
        if expected is not None and self.revision != expected:
            raise Conflict(self.revision)
        return self

    def describe(self):
        return {"project": self.root.name, "name": self.doc["project"], "revision": self.revision,
                "world": self.doc.get("world", "aster"), "look": self.doc.get("look", "classic"),
                "play": self.doc.get("play", "free"),
                **({"salvage": self.doc["salvage"]} if self.doc.get("play") == "salvage" else {}),
                **({"tempest": self.doc["tempest"]} if self.doc.get("play") == "tempest" else {}),
                "scene": self.doc["scene"], "next_id": self.scene.next_id, "light": self.scene.light,
                "assets": [{"slot": i, "model": name, **self.scene.materials[i]}
                           for i, name in enumerate(self.slots)], "instances": self.scene.instances}

    def stage(self, dest):
        dest.mkdir()
        (dest / "parallax.json").write_bytes(self.meta)
        for item in (self.path, *self.models()):
            target = dest / item.relative_to(self.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copyfile(item, target, follow_symlinks=False)


def query(project, args):
    rows = project.scene.instances
    roles = {}
    play = project.doc.get("play")
    if play == "circuit":
        roles = {row["id"]: ("gate", i) for i, row in enumerate(rows, 1)}
    elif play == "salvage":
        spec = project.doc["salvage"]
        roles = {ident: ("pod", i) for i, ident in enumerate(spec["pods"], 1)}
        roles[spec["depot"]] = ("depot", None)
    elif play == "tempest":
        roles = {ident: (role, None) for role, ident in project.doc["tempest"].items()}

    spatial = args.keys() & {"x", "z", "near_id", "radius"}
    check(spatial in (set(), {"x", "z", "radius"}, {"near_id", "radius"}),
          "Supply x, z and radius together, or near_id and radius.")
    center = args
    if "near_id" in args:
        center = next((row for row in rows if row["id"] == args["near_id"]), None)
        check(center is not None, "Unknown origin ID.")
    found = []
    for row in rows:
        role, order = roles.get(row["id"], ("scenery", None))
        model = project.slots[row["slot"]]
        if (args.get("role", role) != role or args.get("slot", row["slot"]) != row["slot"]
                or args.get("model", "").lower() not in model.lower()):
            continue
        item = {**row, "role": role, "model": model}
        if order is not None:
            item["order"] = order
        if spatial:
            distance2 = sum((row[k] - center[k]) ** 2 for k in ("x", "z"))
            if row["id"] == args.get("near_id") or distance2 > args["radius"] ** 2:
                continue
            item["distance_m"] = round(distance2 ** .5, 4)
        found.append(item)
    if spatial:
        found.sort(key=lambda item: (item["distance_m"], item["id"]))
    return {"project": project.root.name, "revision": project.revision, "count": len(found),
            "matches": found[:args.get("limit", 128)]}


def profile(sdk, candidate, args):
    frames, size, quality = args.get("frames", 120), args.get("size", "1600x900"), args.get("quality", "high")
    command = view_command(sdk, candidate, args) + ["--bench", str(frames), "--profile",
                                                  "--size", size, "--quality", quality]
    stats = subprocess.run(command, cwd=sdk, timeout=90, env=runtime_env(), stdin=subprocess.DEVNULL,
                           capture_output=True)
    text = stats.stdout.decode("ascii", errors="replace")
    fixed = re.search(r"(?m)^Fixed view \| (\d+) frames \| (\d+) ns median \| (\d+) ns p95 "
                      r"\| (\d+) ns p99 \| (\d+) ns max\r?$", text)
    gpu = re.search(r"(?m)^Profile fixed \| (\d+) frames .*? \| (\d+) hitches \| "
                    r"GPU (\d+\.\d+) med / (\d+\.\d+) p95 ms \|", text)
    check(not stats.returncode and fixed and gpu and int(fixed[1]) == int(gpu[1]) == frames,
          "Missing native benchmark. Check SDK, placements, GPU and camera.")
    ms = [int(ns) / 1e6 for ns in fixed.groups()[1:]]
    check(0 < ms[0] and sorted(ms) == ms and int(gpu[2]) <= frames, "Invalid native benchmark.")
    details = stats.stderr.decode("utf-8", errors="replace")
    renderer = next((line[:220] for line in details.splitlines() if line.startswith("GL ")), None)
    stages = re.search(r"avg sim (\d+\.\d+) / stream (\d+\.\d+) / cull (\d+\.\d+) / draw (\d+\.\d+) ms", text)
    budget = args.get("budget_ms", 1000 / 60)
    return {"frames": frames, "warmup": 24, "size": size, "quality": quality,
            "camera": {"shot": "hero", **{k: args[k] for k in CAMERA if k in args}},
            "renderer": renderer, "measurement": "fixed_offscreen", "proposed": "operations" in args,
            "frame_ms": dict(zip(("median", "p95", "p99", "worst"), ms)),
            "hitches_over_16_67_ms": int(gpu[2]), "p95_budget_ms": budget,
            "within_budget": ms[1] <= budget,
            "mean_stage_ms": dict(zip(("sim", "stream", "cull", "draw"), map(float, stages.groups()))) if stages else None,
            "gpu_ms": ({"median": float(gpu[3]), "p95": float(gpu[4])} if float(gpu[3]) > 0 else None)}


def sites(sdk, project, args):
    world = project.doc.get("world", "aster")
    x, z, step = args["x"], args["z"], args["step"]
    cmd = [sdk / "bin" / ("survey" + EXT), "--sites", world, str(x), str(z), str(step)]
    result = subprocess.run(cmd, cwd=sdk, timeout=30, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    check(not result.returncode and len(result.stdout) <= 32768, "Build bin/survey with --sites support.")
    data = json.loads(result.stdout, object_pairs_hook=unique)
    message = "Unexpected terrain survey result."
    check(isinstance(data, dict) and data.get("world") == world and data.get("x") == x
          and data.get("z") == z and data.get("step") == step and type(data.get("seed")) is int
          and data["seed"] == WORLD_SEEDS[world] and isinstance(data.get("sites"), list) and 1 <= len(data["sites"]) <= 81, message)
    for site in data["sites"]:
        check(isinstance(site, dict) and type(site.get("dry")) is bool
              and all(type(site.get(k)) is int and abs(site[k]) <= 1850 for k in ("x", "z"))
              and all(type(site.get(k)) in (int, float) and abs(site[k]) < 1e9
                      for k in ("height", "relief")), message)
    return {**data, "project": project.root.name, "revision": project.revision}


def audit_site(sdk, candidate, args):
    rows = {p["id"]: p for p in candidate.scene.instances}
    ident = args["id"]
    check(ident in rows, "Unknown placement ID after applying the proposed operations.")
    world = candidate.doc.get("world", "aster")
    length, width = args.get("length", 8), args.get("width", 2)
    cmd = [sdk / "bin" / ("survey" + EXT), "--audit-site", world, str(ident), str(length), str(width),
           candidate.path, *candidate.models()]
    result = subprocess.run(cmd, cwd=sdk, timeout=30, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    check(not result.returncode and len(result.stdout) <= 4096,
          "Site audit failed. Check bin/survey, model support and footprint limits in SITE.md.")
    data = json.loads(result.stdout, object_pairs_hook=unique)
    message = "Unexpected site audit result."
    expected = {"seed": WORLD_SEEDS[world],
                "id": ident, "length": length, "width": width}
    check(isinstance(data, dict) and set(data) == {*expected, "world", "half_x", "half_z", "footprint", "approach"}
          and data["world"] == world
          and all(type(data[k]) is int and data[k] == v for k, v in expected.items())
          and all(type(data[k]) in (int, float) and 0.001 <= data[k] <= 100 for k in ("half_x", "half_z")), message)
    for key in ("footprint", "approach"):
        area = data[key]
        check(isinstance(area, dict)
              and set(area) == {"low", "high", "grade", "flooded", "steep", "blocker", "clear"}
              and all(type(area[k]) in (int, float) and abs(area[k]) < 1e9 for k in ("low", "high", "grade"))
              and area["low"] <= area["high"] and area["grade"] >= 0
              and type(area["blocker"]) is int and area["blocker"] != ident
              and (area["blocker"] == 0 or area["blocker"] in rows)
              and area["flooded"] is (area["low"] < 0.5) and area["steep"] is (area["grade"] > 0.5)
              and area["clear"] is (not (area["flooded"] or area["steep"] or area["blocker"])), message)
    return {**data, "placement": rows[ident], "proposed": "operations" in args}


def runtime_env():
    return dict(os.environ, SDL_VIDEO_DRIVER="offscreen", SDL_VIDEODRIVER="offscreen",
                SDL_AUDIO_DRIVER="dummy", __GL_SHADER_DISK_CACHE="0", MESA_SHADER_CACHE_DISABLE="true")


def invoke(sdk, command, message, timeout=60):
    result = subprocess.run(command, cwd=sdk, timeout=timeout, env=runtime_env(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    check(result.returncode == 0, message)


def screenshot(capture):
    image = read(capture, 8 << 20)
    check(image[:8] == b"\x89PNG\r\n\x1a\n" and image[12:24] == struct.pack(">4sII", b"IHDR", 800, 450),
          "Invalid player image.")
    return image


def view_command(sdk, project, args):
    cmd = [sdk / "bin" / ("parallax" + EXT), "--play-project", project.root]
    if args.get("shot") == "play":
        check(project.doc.get("play") in PLAYABLE and "focus_id" not in args,
              "The play shot requires Circuit, Salvage or Tempest and cannot focus on an individual ID.")
    else:
        cmd += ["--shot", args.get("shot", "hero")]
    if "focus_id" in args:
        check(any(p["id"] == args["focus_id"] for p in project.scene.instances),
              "focus_id is absent from the resulting scene.")
        cmd += ["--focus-id", str(args["focus_id"])]
    if "weather" in args:
        cmd += ["--weather", str(args["weather"])]
    if args.get("safe_fx"):
        cmd += ["--safe-fx"]
    return cmd


def render(sdk, project, args):
    capture = project.root.parent / "capture.png"
    cmd = view_command(sdk, project, args) + ["--capture", capture, "--size", "800x450"]
    invoke(sdk, cmd, "Player validation failed. Check dry land, model support and offscreen OpenGL.")
    return screenshot(capture)


def playtest(sdk, project):
    mode = project.doc.get("play")
    check(mode in PLAYABLE, "The QA pilot requires Circuit, Salvage or Tempest.")
    targets = len(project.scene.instances)
    if mode == "salvage":
        targets = len(project.doc["salvage"]["pods"])
    elif mode == "tempest":
        targets = len(TEMPEST)
    capture = project.root.parent / "finish.png"
    cmd = [sdk / "bin" / ("parallax" + EXT), f"--{mode}-replay", project.root,
           "--capture", capture, "--size", "800x450", "--quality", "balanced"]
    inconclusive = {"status": "inconclusive", "total": targets,
                    "message": "The QA pilot reached its time limit. A human may still complete the course."}
    try:
        result = subprocess.run(cmd, cwd=sdk, timeout=45, env=runtime_env(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except subprocess.TimeoutExpired:
        return {**inconclusive, "reason": "process_timeout"}, None
    if result.returncode and b"Course timed out." in result.stderr.splitlines():
        return {**inconclusive, "reason": "course_timeout"}, None
    proof = re.search(rb"(?m)^Course complete \| ([0-9]{1,3})/([0-9]{1,3}) \| "
                      rb"([0-9]{1,10}) points \| ([0-9]{1,8}) ticks\r?$", result.stderr)
    check(not result.returncode and proof, "Project replay failed without a verified finish.")
    completed, total, score, ticks = map(int, proof.groups())
    points = 250 if mode == "salvage" else 100
    check(completed == total == targets and ticks > 0 and score == targets * points,
          "Inconsistent project result.")
    return {"status": "complete", "completed": completed, "total": total, "score": score,
            "ticks": ticks, "ticks_per_second": 120}, screenshot(capture)


def scaffold(sdk, dest, args):
    command = [sys.executable, "-I", "-B", sdk / "tools/px.py", "new", dest,
               "--name", args["project"], "--template", args.get("template", "blank"),
               "--look", args.get("look", "cinematic")]
    # px new owns world defaults for the Hub, CLI and agents.
    if "world" in args:
        check(args["world"] != "grid" or args.get("template", "blank") == "blank",
              "The grid requires the blank template.")
        command += ["--world", args["world"]]
    if "mass" in args:
        check(args.get("template") == "salvage", "Only Salvage accepts cargo mass.")
        command += ["--mass", str(args["mass"])]
    invoke(sdk, command, "SDK creation failed. Check template, world and package name.")


def add_asset(sdk, project, args):
    slot = len(project.slots)
    check(slot < 8, "All eight asset slots are active.")
    kind = args["asset"]
    forge = kind.startswith("forge_")
    check(("seed" not in args or forge) and ("stories" not in args or kind == "forge_lookout")
          and ("bays" not in args or kind == "forge_station"), "Invalid Forge options for asset.")
    relative = f"models/{kind}_{secrets.token_hex(8)}.glb"
    dest = project.root / relative
    dest.parent.mkdir(exist_ok=True)
    if forge:
        cmd = [sdk / "bin" / ("forge" + EXT), dest, "--kind", kind[6:]]
        for opt in ("seed", "bays", "stories"):
            if opt in args:
                cmd.extend(["--" + opt, str(args[opt])])
        invoke(sdk, cmd, "Local Forge generation failed.")
    else:
        shutil.copyfile(sdk / "models" / (kind + ".glb"), dest)
    # Preserve extension fields exactly, including arbitrary-precision numbers.
    extra = f',\n  "{KEYS[slot]}": "{relative}"\n}}\n'.encode("ascii")
    (project.root / "parallax.json").write_bytes(project.meta.rstrip()[:-1] + extra)
    return {"added_slot": slot}


def export(sdk, project, out):
    invoke(sdk, [sys.executable, "-I", "-B", sdk / "tools/player.py", project.root, "--out", out],
           "Export failed. Check project data, local host and offscreen OpenGL.", 120)
    binaries = [p for p in directory(out / "bin").iterdir() if p.name != "player.px"]
    check(len(binaries) == 1 and binaries[0].is_file() and not binaries[0].is_symlink()
          and (out / "bin/player.px").is_file(), "Player build incomplete.")
    return binaries[0].name


# Stop growth instead of deleting a user's restore points. The operator
# can archive an inactive project's history and then resume publication.
STORAGE_LIMITS = {".mcp-history": 2048, ".mcp-baselines": 256}


def storage(folder, available=False):
    limit = STORAGE_LIMITS[folder.name]
    count = 0
    if os.path.lexists(folder):
        for path in directory(folder).iterdir():
            count += 1
            if count >= limit:
                break
    if available:
        check(count < limit, f"{folder.name} full. Archive older files before writing another entry.")
    return {"capacity": limit, "remaining": limit - count}


def history(root, before=None, baselines=False):
    folder = root / (".mcp-baselines" if baselines else ".mcp-history")
    key = "baselines" if baselines else "snapshots"
    token = BASELINE if baselines else SNAPSHOT
    check(before is None or re.fullmatch(token, before), "Page with a token from the same history.")
    capacity = storage(folder)
    if not os.path.lexists(folder):
        return {key: [], "more": False, **capacity}
    entries = heapq.nlargest(65, (p.name for p in directory(folder).iterdir()
                                 if re.fullmatch(token, p.name) and (before is None or p.name < before)
                                 and stat.S_ISREG(p.lstat().st_mode)))
    return {key: entries[:64], "more": len(entries) > 64, **capacity}


def restore(project, staged, snapshot):
    path = directory(project.root / ".mcp-history") / snapshot
    if path.suffix == ".pxs":
        previous = Scene.parse(read(path, SCENE_LIMIT), len(staged.slots))
        previous.next_id = max(previous.next_id, staged.scene.next_id)
        staged.path.write_bytes(previous.encode())
    else:
        previous = read(path, MANIFEST_LIMIT)
        doc, slots = manifest(previous)
        # A bindings-only revert must not overwrite unrelated SDK changes.
        for d in (doc, staged.doc):
            for key in KEYS[2:]:
                d.pop(key, None)
        check(doc == staged.doc, "Manifest changed since that snapshot. Cannot restore asset bindings.")
        for name in slots:
            source = resource(project.root, name, ".glb")
            regular(source, MODEL_LIMIT)
            target = staged.root / name
            target.parent.mkdir(exist_ok=True, parents=True)
            if not target.exists():
                shutil.copyfile(source, target, follow_symlinks=False)
        (staged.root / "parallax.json").write_bytes(previous)


def dependencies(staged):
    """Fingerprint only the pinned manifest and ordered staged model bytes."""
    digest = hashlib.sha256(staged.meta)
    for path in staged.models():
        with open(path, "rb", opener=opener_nofollow) as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


def freeze(staged, revision, camera, image):
    # Check that this renderer is compatible before publishing anything.
    review.rgb(image)
    header = {"schema": 1, "project": staged.root.name, "revision": revision,
              "camera": camera, "dependencies": dependencies(staged), "slots": len(staged.slots),
              "scene": staged.raw.decode("ascii")}
    raw = json.dumps(header, separators=(",", ":")).encode("ascii")
    check(len(raw) <= 65536, "Baseline scene metadata is too large.")
    payload = raw + b"\n" + image
    token = f"{time.time_ns():019d}-{hashlib.sha256(payload).hexdigest()}.pxb"
    temp = staged.root.parent / "approved.pxb"
    write_new(temp, payload)
    return token, temp


def thaw(project, token):
    path = directory(project.root / ".mcp-baselines") / token
    payload = read(path, (8 << 20) + (64 << 10) + 1)
    check(token[20:-4] == hashlib.sha256(payload).hexdigest(), "Baseline content changed.")
    raw, sep, image = payload.partition(b"\n")
    check(sep and len(raw) <= 65536 and image, "Invalid baseline framing.")
    header = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
    validate_header = {"schema": integer(1, 1), "project": pattern(NAME),
                       "revision": WRITE["revision"], "dependencies": WRITE["revision"],
                       "slots": integer(2, 8)}
    check(isinstance(header, dict) and {"scene", "camera"} <= header.keys(), "Invalid baseline.")
    camera, text = header.pop("camera"), header.pop("scene")
    validate(header, obj(validate_header, *validate_header))
    validate(camera, obj(CAMERA, "shot"))
    check(header["project"] == project.root.name and isinstance(text, str) and len(text) <= SCENE_LIMIT,
          "Wrong project or invalid baseline scene.")
    base = Scene.parse(text.encode("ascii"), header["slots"])
    return header, base, camera, image


def rebase(current, staged, baseline, operations):
    header, base, _, _ = baseline
    if header["dependencies"] != dependencies(staged):
        raise Conflict(current.revision, [{"reason": "manifest_or_models_changed"}])
    # A legacy scene has positional IDs. A changed legacy file could refer
    # to completely different objects. V4 writes retain the assigned IDs.
    if not current.raw.startswith(b"PARALLAX 4") and current.revision != header["revision"]:
        raise Conflict(current.revision, [{"reason": "legacy_positional_ids"}])
    issues = review.conflicts(base, current.scene, operations, current.doc.get("play") == "circuit")
    if issues:
        raise Conflict(current.revision, issues)
    return {"base_revision": header["revision"], "changes_since_base": review.scene_delta(base, current.scene)}


def compare(candidate, baseline, args, image):
    header, base, camera, approved = baseline
    metrics, strip = review.compare(approved, image, args.get("tolerance", 8),
                                    args.get("max_changed_pixels", 0), args.get("include_image", True))
    return {**metrics, "baseline": args["baseline"], "base_revision": header["revision"],
            "camera": camera, "proposed": "operations" in args,
            "dependencies_changed": header["dependencies"] != dependencies(candidate),
            "changes": review.scene_delta(base, candidate.scene)}, strip


def layout_warnings(project):
    rows = project.scene.instances
    issues = []
    seen = {}
    for item in rows:
        pos = item["x"], item["z"]
        if pos in seen:
            issues.append({"code": "shared_center", "ids": [seen[pos], item["id"]],
                           "message": "Placements share the same ground point. Check their collision."})
        seen[pos] = item["id"]
    if project.doc.get("play") == "circuit":
        for a, b in zip(rows, rows[1:]):
            d2 = (a["x"] - b["x"])**2 + (a["z"] - b["z"])**2
            if d2 <= 24**2:
                issues.append({"code": "gate_spacing", "ids": [a["id"], b["id"]],
                               "message": "Space consecutive 12 m gate spheres more than 24 m apart."})
    return issues


def diagnose(sdk, library, root, stage, args):
    """Separate content errors from missing host support and advisory playability checks."""
    with lock(root):
        try:
            current = Project(root)
        except (OSError, ValueError, RecursionError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Check required regular files and paths."
            return {"project": root.name, "status": "invalid", "stage": "load", "message": message}, None
        current.expect(args.get("revision"))
        current.stage(stage)
    result = {"project": root.name, "revision": current.revision, "proposed": "operations" in args}
    staged = Project(stage)
    try:
        if "operations" in args:
            result["added_ids"] = staged.scene.apply(args["operations"], len(staged.slots))
            staged.path.write_bytes(staged.scene.encode())
            staged = Project(stage)
    except ValueError as exc:
        result.update(status="invalid", stage="patch", message=str(exc))
    else:
        issues = layout_warnings(staged)
        result.update(status="warning" if issues else "ok", stage="render", issues=issues)
        try:
            with lock(library, True):
                render(sdk, staged, {"shot": "vista"})
        except (ValueError, OSError, subprocess.TimeoutExpired):
            # A generic native open failure does not prove the project is bad.
            # Probe up to eight affected placements using the actual Blood sampler.
            result.update(status="inconclusive", message="Check the native host, GLBs and offscreen OpenGL.")
            ids = [op["id"] for op in args.get("operations", []) if op["op"] == "edit"]
            ids.extend(result.get("added_ids", []))
            rows = sorted(staged.scene.instances, key=lambda p: p["id"] not in ids)
            result["sampled_ids"] = []
            for item in rows[:8]:
                try:
                    data = sites(sdk, staged, {"x": item["x"], "z": item["z"], "step": 1})
                    site = next(p for p in data["sites"] if (p["x"], p["z"]) == (item["x"], item["z"]))
                except (ValueError, OSError, subprocess.TimeoutExpired, StopIteration):
                    issues.append({"code": "survey_unavailable", "message": "Check bin/survey."})
                    break
                result["sampled_ids"].append(item["id"])
                if not site["dry"]:
                    result.update(status="invalid", message="Move wet placements onto dry land.")
                    issues.append({"code": "wet_site", "id": item["id"], "height_m": site["height"],
                                   "x": item["x"], "z": item["z"]})
    with lock(root):
        Project(root).expect(current.revision)
    return result, None


def write_new(path, data):
    with path.open("xb") as stream:
        try:
            if isinstance(data, Path):
                with data.open("rb") as source:
                    shutil.copyfileobj(source, stream)
            else:
                stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except OSError:
            if os.path.samestat(os.fstat(stream.fileno()), path.lstat()):
                path.unlink()
            raise


def snapshot_name(suffix):
    return f"{time.time_ns():019d}-{secrets.token_hex(6)}{suffix}"


def commit(original, candidate, add, token=None):
    meta = original.meta != candidate.meta
    target = original.root / "parallax.json" if meta else original.path
    old, new = (original.meta, candidate.meta) if meta else (original.raw, candidate.raw)
    check(old != new, "No change to publish.")
    folder = original.root / ".mcp-history"
    folder.mkdir(exist_ok=True, mode=0o700)
    token = token or snapshot_name(target.suffix)
    check(re.fullmatch(SNAPSHOT, token) and token.endswith(target.suffix), "Invalid snapshot name.")
    storage(folder, available=True)
    snapshot = directory(folder) / token
    # A new immutable model becomes visible to the engine only when the
    # manifest switches. Never delete a user model on revert or rollback.
    write_new(snapshot, old)
    try:
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".mcp-save-") as tmp:
            swap = Path(tmp) / "new"
            write_new(swap, new)
            if add:
                model_dir = original.root / "models"
                model_dir.mkdir(exist_ok=True)
                model = directory(model_dir) / Path(candidate.slots[-1]).name
                write_new(model, candidate.root / candidate.slots[-1])
            try:
                os.replace(swap, target)
            except OSError:
                if add:
                    model.unlink()
                raise
    except (OSError, ValueError):
        snapshot.unlink()
        raise
    return token


def library_list(library, after):
    found = []
    for path in sorted(library.iterdir()):
        if not re.fullmatch(NAME, path.name) or path.name <= after:
            continue
        try:
            with lock(path):
                Project(path)
        except (OSError, ValueError, RecursionError):
            continue
        found.append(path.name)
        if len(found) > 64:
            break
    return {"projects": found[:64], "more": len(found) > 64}


def call(sdk, configured, name, args):
    validate(args, TOOLS[name][1])
    check(os.name == "posix", "Project MCP requires POSIX directory locks.")
    check(configured and Path(configured).is_absolute() and Path(configured).parent != Path(configured),
          "Set PARALLAX_PROJECTS to an existing absolute project library.")
    library = directory(Path(configured))
    if name == "project_list":
        return library_list(library, args.get("after", "")), None

    root = library / args["project"]
    if name in TEAM_TOOLS:
        if __package__:
            from . import team
        else:
            import team
        return team.tool(sdk, root, name, args)
    if name == "project_query":
        with lock(root):
            current = Project(root).expect(args.get("revision"))
            return query(current, args), None
    if name in ("project_history", "project_inspect"):
        with lock(root):
            current = Project(root)
            result = current.describe() if name == "project_inspect" else {
                "revision": current.revision, **history(root, args.get("before"), args.get("baselines", False))}
            return result, None
    if name == "project_sites":
        with lock(root):
            current = Project(root).expect(args.get("revision"))
        result = sites(sdk, current, args)
        with lock(root):
            Project(root).expect(current.revision)
        return result, None

    with tempfile.TemporaryDirectory(dir=library, prefix=".mcp-") as tmp:
        stage = Path(tmp) / root.name
        if name == "project_diagnose":
            return diagnose(sdk, library, root, stage, args)
        if name == "project_create":
            with lock(library, True):
                check(not os.path.lexists(root), "Project destination already exists.")
                scaffold(sdk, stage, args)
                image = render(sdk, Project(stage), args)
                check(not os.path.lexists(root), "Project destination already exists.")
                publish(stage, root)
                return Project(root).describe(), image if args.get("include_image") else None

        extra = {}
        with lock(root):
            current = Project(root).expect(args.get("revision"))
            # Fail before an expensive render if the publication location is
            # linked. Revalidate inside the final write lock as well.
            if name not in READ_ONLY and not args.get("dry_run"):
                output = root / {"project_export": "builds", "project_baseline": ".mcp-baselines"}.get(
                    name, ".mcp-history")
                if os.path.lexists(output):
                    directory(output)
                if name == "project_add_asset" and os.path.lexists(root / "models"):
                    directory(root / "models")
            if name in ("project_compare", "project_merge"):
                baseline = thaw(current, args["baseline"])
            current.stage(stage)
            staged = Project(stage)
            if name == "project_revert":
                restore(current, staged, args["snapshot"])
        camera = args
        if name == "project_baseline":
            camera = {"shot": "hero" if "focus_id" in args else "vista",
                      **{k: args[k] for k in CAMERA if k in args}}
        elif name == "project_compare":
            camera = baseline[2]
        elif name == "project_merge":
            extra = rebase(current, staged, baseline, args["operations"])
        if "operations" in args:
            extra["added_ids"] = staged.scene.apply(args["operations"], len(staged.slots))
            staged.path.write_bytes(staged.scene.encode())
        elif name == "project_add_asset":
            extra = add_asset(sdk, staged, args)
        elif name == "project_audit_site":
            # Convert older layouts to the Survey interchange format in the private copy only.
            staged.path.write_bytes(staged.scene.encode())
        candidate = Project(stage)
        if name == "project_audit_site":
            extra.update(audit_site(sdk, candidate, args))
            with lock(root):
                Project(root).expect(current.revision)
            return {"project": root.name, "revision": current.revision, **extra}, None
        # Serialize offscreen GPU launches per library. Leave the project lock
        # free during rendering, then compare the original revision once more.
        with lock(library, True):
            if name == "project_export":
                built = Path(tmp) / "exported.player"
                binary = export(sdk, candidate, built)
            elif name == "project_profile":
                extra.update(profile(sdk, candidate, args))
                image = None
            elif name == "project_playtest":
                result, image = playtest(sdk, candidate)
                extra.update(result, proposed="operations" in args)
            else:
                image = render(sdk, candidate, camera)
        if name == "project_baseline":
            token, frozen = freeze(candidate, current.revision, camera, image)
        elif name == "project_compare":
            metrics, image = compare(candidate, baseline, args, image)
            extra.update(metrics)
        with lock(root, name not in READ_ONLY and not args.get("dry_run")):
            original = Project(root).expect(current.revision)
            if name == "project_baseline":
                folder = root / ".mcp-baselines"
                folder.mkdir(exist_ok=True, mode=0o700)
                storage(folder, available=True)
                publish(frozen, directory(folder) / token)
                return {"project": root.name, "revision": original.revision, "camera": camera,
                        "baseline": token}, image if args.get("include_image", True) else None
            if name == "project_export":
                builds = root / "builds"
                builds.mkdir(exist_ok=True)
                out = directory(builds) / f"player-{secrets.token_hex(8)}"
                check(not os.path.lexists(out), "Output already exists.")
                publish(built, out)
                return {"revision": original.revision,
                        "player": (out / "bin" / binary).relative_to(library).as_posix()}, None
            if name in READ_ONLY:
                return {"project": root.name, "revision": original.revision, **extra}, image
            if args.get("dry_run"):
                result = {**candidate.describe(), "revision": original.revision, "dry_run": True}
            elif name == "project_merge" and candidate.raw == original.raw:
                result = {**original.describe(), "unchanged": True}
            else:
                token = commit(original, candidate, name == "project_add_asset")
                result = {**Project(root).describe(), "snapshot": token}
            return {**result, **extra}, image if args.get("include_image") else None
