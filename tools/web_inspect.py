"""One-shot, opt-in inspection of a privately built browser package."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile


CHROMES = ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser")
VIEWS = {"desktop": (1280, 720), "compact": (960, 540), "phone": (390, 844)}


def dependencies():
    node = shutil.which("node")
    chrome = os.environ.get("PARALLAX_CHROME")
    if not chrome:
        chrome = next((p for name in CHROMES if (p := shutil.which(name))), None)
    if not node or not chrome or not Path(chrome).is_absolute() or not os.access(chrome, os.X_OK):
        raise ValueError("Browser preview needs Node.js and Chrome or Chromium. Set PARALLAX_CHROME to its absolute path.")
    # Resolve from the operator's CLI installation, never a project's node_modules.
    module = os.environ.get("PARALLAX_PLAYWRIGHT")
    candidates = [Path(module)] if module else []
    if not module and (cli := shutil.which("playwright")):
        candidates = [Path(cli).resolve().parent, Path(cli).parent.parent / "playwright"]
    for path in candidates:
        if path.is_absolute() and path.name == "playwright" and (path / "index.mjs").is_file():
            return node, chrome, path.resolve() / "index.mjs"
    raise ValueError("Browser preview needs Playwright for Node.js. Set PARALLAX_PLAYWRIGHT to its absolute package directory.")


def capture(sdk, build, args):
    width, height = VIEWS[args.get("viewport", "desktop")]
    request = dict(width=width, height=height, backend=args.get("backend"), steps=args.get("steps", []),
                   focus=args.get("focus_id"))
    info, (png,) = inspect(sdk, build, request, ["frame.png"])
    info["sha256"] = hashlib.sha256(png).hexdigest()
    return info, png


def frames(sdk, build, moments, size, *, resume_at=None, backend=None, motion=None, visibility=None, pick=None, sun=None):
    """Exact moments of the plan inside a game package. PLAY.md section 13 describes them."""
    request = dict(width=size[0], height=size[1], moments=[int(m) if m.isdigit() else m for m in moments])
    if backend:
        request["backend"] = backend
    if motion is not None:
        request["motion"] = motion
    if visibility is not None:
        request["visibility"] = visibility
    if pick is not None:
        request["pick"] = pick
        if sun:
            request["sun"] = sun
    if resume_at is not None:
        request["resume_at"] = resume_at
    return inspect(sdk, build, request, [f"{i}.png" for i in range(len(moments))])


def inspect(sdk, build, request, files):
    """Only launch against a freshly built package inside the staging directory."""
    node, chrome, module = dependencies()
    width, height = request["width"], request["height"]
    with tempfile.TemporaryDirectory(dir=build.parent, prefix=".view-") as tmp:
        # Do not inherit browser flags, profile, Node options, proxy settings, tokens
        # or user caches. Preserve the operator's hybrid laptop graphics selection.
        env = {k: v for k, v in os.environ.items() if k in (
            "PATH", "LANG", "LC_ALL", "DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR",
            "XDG_SESSION_TYPE", "PARALLAX_PREVIEW_VULKAN", "__NV_PRIME_RENDER_OFFLOAD", "__GLX_VENDOR_LIBRARY_NAME",
            "__VK_LAYER_NV_optimus", "__EGL_VENDOR_LIBRARY_FILENAMES", "DRI_PRIME")}
        env.update(dict.fromkeys(("HOME", "TMPDIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
                                  "XDG_DATA_HOME", "__GL_SHADER_DISK_CACHE_PATH"), tmp))
        cmd = [node, "--no-addons", sdk / "tools/web_inspect.mjs", module, chrome, build]
        try:
            result = subprocess.run(cmd, input=json.dumps(request).encode(), env=env,
                                    cwd=tmp, capture_output=True, timeout=45)
        except subprocess.TimeoutExpired as error:
            raise ValueError("Browser preview exceeded 45 seconds. Try fewer frames or a compact viewport.") from error
        if result.returncode:
            reason = result.stderr.decode(errors="replace")[:350]
            raise ValueError("Browser preview failed. " + reason)
        if len(result.stdout) > 65536:
            raise ValueError("Invalid browser preview output.")
        images = []
        for name in files:
            frame = Path(tmp) / name
            if not frame.is_file() or frame.stat().st_size > 4 << 20:
                raise ValueError("Invalid browser preview output.")
            png = frame.read_bytes()
            if (png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:24] != struct.pack(">4sII", b"IHDR", width, height)
                    or png[-8:] != b"IEND\xaeB`\x82"):
                raise ValueError("Invalid browser frame.")
            images.append(png)
        return json.loads(result.stdout), images
