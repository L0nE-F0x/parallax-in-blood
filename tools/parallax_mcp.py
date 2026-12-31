"""Local Parallax editor tools. Run with python3 -I -B tools/parallax_mcp.py."""

import base64
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import traceback

# Isolated mode omits the script directory. Add only trusted local tools.
sys.dont_write_bytecode = True
if __package__:
    from .refine_blender import refine
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from refine_blender import refine

ROOT = Path(__file__).resolve().parents[1]
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MODEL = r"(?:models|imports)/[a-zA-Z0-9][a-zA-Z0-9_. -]{0,110}\.glb"
NAME = r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}"
LAYOUT = rf"layouts/{NAME}\.pxs"
LIGHTS = {"exposure": (-20, 20), "sun": (0, 10), "cloud": (0, 10)}
PROP = {"x": (-1850, 1850), "z": (-1850, 1850), "height": (1, 100), "yaw": (0, 359)}
SLOT = {"slot": (0, 1)}
MAX_LINE = 65536
PROJECT_LINE = 1 << 20  # A recorded plan can hold 20000 steps.
PNG = b"\x89PNG\r\n\x1a\n"


def fields(bounds):
    return {k: {"type": "integer", "minimum": lo, "maximum": hi}
            for k, (lo, hi) in bounds.items()}


def schema(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


FORGE_KINDS = ["lookout", "station", "beacon", "cottage", "chandlery", "boathouse", "lamp"]
TOOLS = {
    "list_models": ("List local GLBs and saved layouts for previews.", schema({})),
    "refine_model": (
        "Use offline Blender to clean and simplify a local textured static GLB. "
        "Save a new copy in imports/. Defaults to 12000 target triangles and two smoothing passes.",
        schema({"model": {"type": "string", "pattern": f"^{MODEL}$"},
                "name": {"type": "string", "pattern": f"^{NAME}$"},
                **fields({"triangles": (500, 100000), "smooth": (0, 4)})}, ["model", "name"])),
    "create_layout": (
        "Save a NEW layout. Slot 0 (default) uses model, slot 1 uses second. Use metres for "
        "x, z and height, degrees for yaw. Omit instances for one 30 m prop at the harbor.",
        schema({"name": {"type": "string", "pattern": f"^{NAME}$"}, **fields(LIGHTS),
                "instances": {"type": "array", "minItems": 1, "maxItems": 16,
                              "items": schema(fields(PROP | SLOT), PROP)}}, ["name"])),
    "forge_model": (
        "Generate a new procedural static GLB in imports/ using local Parallax Forge. "
        "Lookout accepts stories 1..5 and station accepts bays 1..4.",
        schema({"name": {"type": "string", "pattern": f"^{NAME}$"},
                "kind": {"type": "string", "enum": FORGE_KINDS},
                **fields({"seed": (0, 2147483647), "stories": (1, 5), "bays": (1, 4)})}, ["name"])),
    "render_preview": (
        "Render a local harbor layout into a new PNG. Slot 1 defaults to models/lookout.glb. "
        "Set include_image to receive the PNG inline as well as its path.",
        schema({"model": {"type": "string", "pattern": f"^{MODEL}$"},
                "second": {"type": "string", "pattern": f"^{MODEL}$"},
                "layout": {"type": "string", "pattern": f"^{LAYOUT}$"},
                "include_image": {"type": "boolean"}}, ["model"])),
}


def directory(parent, name, create=False):
    path = parent / name
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"Expected a local {name}/ directory without symlinks.")
    return path


def local_file(path, pattern):
    if not isinstance(path, str) or not re.fullmatch(pattern, path) or ".." in path:
        raise ValueError("Use an exact project-relative path from list_models.")
    folder, name = path.split("/")
    candidate = directory(ROOT, folder) / name
    if not stat.S_ISREG(candidate.lstat().st_mode):
        raise ValueError("Expected an existing regular file without symlinks.")
    return candidate


def listing(folder, pattern):
    if not (ROOT / folder).exists():
        return []
    found = []
    for p in directory(ROOT, folder).iterdir():
        path = f"{folder}/{p.name}"
        if re.fullmatch(pattern, path) and ".." not in path and stat.S_ISREG(p.lstat().st_mode):
            found.append(path)
    return sorted(found)


def row(values, bounds):
    if not isinstance(values, dict) or values.keys() != bounds.keys():
        raise ValueError(f"Expected exactly {', '.join(bounds)}.")
    for key, (low, high) in bounds.items():
        if type(values[key]) is not int or not low <= values[key] <= high:
            raise ValueError(f"{key} must be an integer in [{low}, {high}].")
    return " ".join(str(values[k]) for k in bounds)


def create_layout(args):
    name = args["name"]
    if not isinstance(name, str) or not re.fullmatch(NAME, name):
        raise ValueError("Choose a simple name without a path or extension.")
    lights = {"exposure": 0, "sun": 3, "cloud": 8}
    lights.update({k: args[k] for k in LIGHTS if k in args})
    items = args.get("instances", [dict(x=-218, z=1202, height=30, yaw=0)])
    if not isinstance(items, list) or not 1 <= len(items) <= 16:
        raise ValueError("Use 1 to 16 instances.")
    placements, slots = [], []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each instance must be an object.")
        prop = item.copy()
        slots.append(row({"slot": prop.pop("slot", 0)}, SLOT))
        placements.append(row(prop, PROP))
    mixed = "1" in slots
    if mixed:
        placements = [f"{p} {s}" for p, s in zip(placements, slots)]
    lines = ["PARALLAX 2" if mixed else "PARALLAX 1", row(lights, LIGHTS), *placements]
    path = directory(ROOT, "layouts", create=True) / f"{name}.pxs"
    with path.open("x", encoding="ascii") as f:
        f.write("\n".join(lines) + "\n")
    return {"layout": f"layouts/{path.name}", "instances": len(items)}


def preview(args):
    cmd = ["./bin/parallax", "--scene", "harbor"]
    for key in ("model", "second"):
        if key in args:
            if local_file(args[key], MODEL).stat().st_size > 128 * 1024 * 1024:
                raise ValueError("The GLB exceeds the 128 MiB import limit.")
            cmd.extend([f"--{key}", args[key]])
    if type(args.get("include_image", False)) is not bool:
        raise ValueError("include_image must be a boolean.")
    local_file("bin/parallax", "bin/parallax")
    if "layout" in args:
        local_file(args["layout"], LAYOUT)
        cmd.extend(["--layout", args["layout"]])
    folder = directory(directory(ROOT, "bin"), "previews", create=True)
    capture = folder / f"{secrets.token_hex(12)}.png"
    relative = str(capture.relative_to(ROOT))
    cmd.extend(["--capture", relative])
    # Keep the exclusive handle open. Only return data from this reservation.
    with capture.open("x+b") as f:
        try:
            env = {**os.environ, "SDL_VIDEODRIVER": "offscreen",
                   "__GL_SHADER_DISK_CACHE": "0", "MESA_SHADER_CACHE_DISABLE": "true"}
            result = subprocess.run(cmd, cwd=ROOT, env=env, timeout=30, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if result.returncode:
                raise ValueError("Render failed. Check GLB format, layout and offscreen OpenGL.")
            if f.read(len(PNG)) != PNG or os.fstat(f.fileno()).st_size > 8 * 1024 * 1024:
                raise ValueError("Renderer did not return a supported PNG.")
            content = [{"type": "text", "text": json.dumps({"preview": relative})}]
            if args.get("include_image"):
                data = base64.b64encode(PNG + f.read()).decode("ascii")
                content.append({"type": "image", "mimeType": "image/png", "data": data})
            return content
        except Exception:
            if os.path.samestat(os.fstat(f.fileno()), capture.lstat()):
                capture.unlink()
            raise


def forge_model(args):
    name = args["name"]
    if not isinstance(name, str) or not re.fullmatch(NAME, name):
        raise ValueError("Choose a simple name without a path or extension.")
    kind = args.get("kind", "lookout")
    if kind not in FORGE_KINDS:
        raise ValueError("Expected one of " + ", ".join(FORGE_KINDS) + ".")
    seed = args.get("seed", 42)
    if type(seed) is not int or not 0 <= seed <= 2147483647:
        raise ValueError("seed must be an integer in [0, 2147483647].")
    if "stories" in args:
        if kind != "lookout":
            raise ValueError("stories applies only to kind 'lookout'.")
        stories = args["stories"]
        if type(stories) is not int or not 1 <= stories <= 5:
            raise ValueError("stories must be an integer in [1, 5].")
    if "bays" in args:
        if kind != "station":
            raise ValueError("bays applies only to kind 'station'.")
        bays = args["bays"]
        if type(bays) is not int or not 1 <= bays <= 4:
            raise ValueError("bays must be an integer in [1, 4].")
    local_file("bin/forge", "bin/forge")
    imports_dir = directory(ROOT, "imports", create=True)
    target = imports_dir / f"{name}.glb"
    try:
        target.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError(f"imports/{name}.glb already exists.")
    relative = f"imports/{name}.glb"
    cmd = ["./bin/forge", relative, "--kind", kind, "--seed", str(seed)]
    if "stories" in args:
        cmd.extend(["--stories", str(args["stories"])])
    if "bays" in args:
        cmd.extend(["--bays", str(args["bays"])])
    result = subprocess.run(cmd, cwd=ROOT, timeout=30, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode:
        raise ValueError("Forge failed. Check bin/forge and arguments.")
    st = target.lstat()
    if not stat.S_ISREG(st.st_mode) or not 28 <= st.st_size <= 128 * 1024 * 1024:
        raise ValueError("Forge did not produce a valid GLB file.")
    with target.open("rb") as f:
        if f.read(8) != b"glTF\x02\x00\x00\x00":
            target.unlink()
            raise ValueError("Forge output is not a valid GLB 2.0 file.")
    return {"model": relative, "kind": kind, "seed": seed, "bytes": st.st_size}


def call(name, args):
    spec = TOOLS[name][1]
    if (not isinstance(args, dict) or args.keys() - spec["properties"].keys()
            or not args.keys() >= set(spec["required"])):
        raise ValueError("Invalid arguments. See tools/list.")
    if name == "render_preview":
        return preview(args)
    if name == "forge_model":
        info = forge_model(args)
    elif name == "refine_model":
        info = refine(ROOT, **args)
    elif name == "create_layout":
        info = create_layout(args)
    else:
        info = {"models": listing("models", MODEL) + listing("imports", MODEL),
                "layouts": listing("layouts", LAYOUT)}
    return [{"type": "text", "text": json.dumps(info)}]


def error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


class Server:
    def __init__(self, *, one_shot=False):
        self.initialized = False
        self.one_shot = one_shot
        binding = tuple(os.environ.get(key) for key in
                        ("PARALLAX_CLIENT", "PARALLAX_LIBRARY_ID", "PARALLAX_DESTINATION_ID"))
        self.binding = binding if any(value is not None for value in binding) else None
        # A partial setup must never fall through to the legacy checkout tools.
        self.library = os.environ.get("PARALLAX_PROJECTS", "" if self.binding else None)
        self.reviewed = None
        self.listed = set()
        limited = os.environ.get("PARALLAX_PROPOSALS_ONLY", "0") != "0"
        lead = os.environ.get("PARALLAX_REVIEW_LEAD") == "1"
        self.tools = {} if limited or lead else TOOLS
        self.guide = None
        self.read_only = {"list_models"}
        if self.library is not None:
            # Opting into a project library removes all legacy checkout tools.
            # Even a misconfigured or empty setting must remain confined.
            if __package__:
                from . import project_mcp
            else:
                import project_mcp
            self.projects = project_mcp
            self.tools = project_mcp.TOOLS
            self.read_only = project_mcp.READ_ONLY
            self.guide = project_mcp.WORKER_LOOP if limited else project_mcp.AUTHOR_LOOP
            # Without bin/play the older tools still work, and gameplay tools give this reason.
            project_mcp.connect(ROOT)
            if os.environ.get("PARALLAX_WEB_PREVIEW") == "1":
                self.tools = {**self.tools, "project_web_preview": project_mcp.WEB_PREVIEW}
                self.read_only = self.read_only | {"project_web_preview"}
            self.role = "author"
            if limited:
                self.role = "worker"
                self.tools = {key: value for key, value in self.tools.items()
                              if key in self.read_only or key == "project_propose"}
            elif lead:
                self.role = "lead"
                self.tools = {**self.tools, "project_decide": project_mcp.DECIDE}

    def invoke(self, name, arguments):
        if name not in self.tools:
            raise ValueError("Tool unavailable for this client.")
        if self.library is None:
            return {"content": call(name, arguments)}
        if self.binding:
            self.projects.check_binding(self.library, self.role, *self.binding)
        if name == "project_decide":
            # One decision per successful visual review on this connection.
            # Review authorizes no other project, patch or scene revision.
            reviewed, self.reviewed = self.reviewed, None
            listed, self.listed = self.listed, set()
            data = self.projects.decide(ROOT, self.library, arguments, reviewed, listed)
            media = None
        else:
            if name == "project_review":
                self.reviewed = None
            if name == "project_proposals":
                self.listed.clear()
            data, media = self.projects.call(ROOT, self.library, name, arguments, role=self.role, one_shot=self.one_shot)
            if (name == "project_review" and "project_decide" in self.tools
                    and "difference" in data and media):
                self.reviewed = (data["project"], data["token"], data["revision"])
            if name == "project_proposals" and "project_decide" in self.tools:
                self.listed = {(data["project"], p["token"], data["revision"]) for p in data["pending"]}
        content = [{"type": "text", "text": json.dumps(data, separators=(",", ":"))}]
        if isinstance(media, self.projects.ReplayMedia):
            content.append({"type": "audio", "mimeType": "audio/wav", "data": base64.b64encode(media.wav).decode("ascii")})
            media = media.png
        if media is not None:
            kind, mime = ("audio", "audio/wav") if name == "project_listen" else ("image", "image/png")
            content.append({"type": kind, "mimeType": mime, "data": base64.b64encode(media).decode("ascii")})
        return {"structuredContent": data, "content": content}

    def handle(self, msg):
        if (not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0"
                or not isinstance(msg.get("method"), str)):
            return error(None, -32600, "Invalid request")
        if "id" not in msg:
            return None  # Notifications must never execute tools.
        rid, method, params = msg["id"], msg["method"], msg.get("params", {})
        if type(rid) not in (int, str):
            return error(None, -32600, "Invalid ID")
        if not isinstance(params, dict):
            return error(rid, -32602, "Expected an object for params")
        if method == "initialize":
            self.reviewed = None
            self.listed.clear()
            version = params.get("protocolVersion")
            result = {"protocolVersion": version if version in VERSIONS else VERSIONS[0],
                      "serverInfo": {"name": "parallax", "version": "1.9.0"},
                      "capabilities": {"tools": {"listChanged": False}}}
            if self.guide:
                # Results name files counted from here. Claude Code cuts longer instructions off at 2 KB.
                place = f"\nResults count paths from {self.library}"
                result["instructions"] = self.guide + (place if len((self.guide + place).encode()) <= 2040 else "")
            self.initialized = True
        elif method == "ping":
            result = {}
        elif not self.initialized:
            return error(rid, -32002, "Initialize first")
        elif method == "tools/list":
            tools = self.tools if self.library is None else self.projects.listing(self.tools)
            result = {"tools": [{"name": name, "description": text, "inputSchema": spec,
                                 # The protocol gives destructiveHint a meaning only for a tool that writes.
                                 "annotations": {"readOnlyHint": name in self.read_only,
                                                 **({} if name in self.read_only else
                                                    {"destructiveHint": name in ("project_patch", "project_revert", "project_merge",
                                                                                 "project_decide")}),
                                                 "openWorldHint": False}}
                                for name, (text, spec) in tools.items()]}
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in self.tools:
                return error(rid, -32602, "Unknown tool")
            try:
                result = self.invoke(name, params.get("arguments", {}))
            except (Exception, SystemExit) as exc:
                # A fault in one tool must never end the connection. The log is for the person who runs the server.
                if not isinstance(exc, ValueError):
                    traceback.print_exc()
                if isinstance(exc, FileExistsError):
                    message = "File already exists. Choose a new name."
                elif isinstance(exc, subprocess.TimeoutExpired):
                    message = f"Local operation timed out after {exc.timeout} seconds."
                elif isinstance(exc, OSError) and not isinstance(exc, ValueError):
                    message = "Check local files, permissions and the Parallax build."
                elif isinstance(exc, RecursionError):
                    message = "Input nested too deeply."
                elif isinstance(exc, MemoryError):
                    message = "This needs more memory than there is. Use fewer or smaller parts."
                elif isinstance(exc, ValueError):
                    message = str(exc)
                else:
                    message = (f"{name} failed inside Parallax ({type(exc).__name__}). Check the arguments against "
                               "tools/list. If they fit, this is a fault in Parallax. The server log has the details.")
                result = {"isError": True, "content": [{"type": "text", "text": message}]}
                if self.library is not None and isinstance(exc, self.projects.Conflict):
                    result["structuredContent"] = exc.details
        else:
            return error(rid, -32601, "Unknown method")
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve(stream):
    server = Server()
    limit = MAX_LINE if server.library is None else PROJECT_LINE
    while line := stream.readline(limit + 1):
        if len(line) > limit:
            while line and not line.endswith(b"\n"):
                line = stream.readline(limit + 1)
            reply = error(None, -32600, "Request too large")
        else:
            try:
                reply = server.handle(json.loads(line))
            except (ValueError, RecursionError):
                reply = error(None, -32700, "Parse error")
            except Exception:
                traceback.print_exc()
                reply = error(None, -32603, "Internal error. The server log has the details.")
        if reply is not None:
            print(json.dumps(reply, separators=(",", ":")), flush=True)


if __name__ == "__main__":
    serve(sys.stdin.buffer)
