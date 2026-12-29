"""Exercise real Studio history for an MCP scenery removal on Linux.

make -j1 bin/parallax bin/play
python3 -IB tools/test_studio_squares.py [NEW_EVIDENCE_DIRECTORY]
"""
import argparse
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


def build(sdk, app):
    """Use the normal event injector in a private runtime copy."""
    flow = runpy.run_path(str(sdk / "tools/test_studio_flow.py"))
    flow["copy_runtime"](app)
    shutil.copyfile(sdk / "tools/test_play_flow.c", app / "tools/test_play_flow.c")
    package = app / "package.blood"
    package.write_text(package.read_text().replace("tools/test_studio_flow.c", "tools/test_play_flow.c"))
    (app / "bin").mkdir()
    subprocess.run([flow["BLOOD"], "build", "--release", "parallax.main", "-o", "bin/flow"],
                   cwd=app, timeout=300, check=True)


OPEN = """wait 8
tap 1031
wait 4
expect tray 5
tap 1050
wait 4
tell changes
expect changes 1
none 1034
none 1056
expect faults 0
"""
CLOSE = """expect dirty 0
expect undo 0
expect faults 0
quit
wait 3
"""


def check(client, app, output, library):
    project = library / "River"
    scene = project / "scene.pxs"
    square = project / "scene.world/0_0.pxs"

    def call(tool, **args):
        result = client.call(tool, project=project.name, **args)
        assert not result.get("isError"), str(result)[:500]
        return result["structuredContent"]

    def studio(which, steps):
        env = dict(os.environ, PX_PLAY_SCRIPT="/dev/stdin", PX_PLAY_PROJECT=str(project),
                   PX_PLAY_SHOTS=str(output), PX_PLAY_SIZE="1600x900")
        script = OPEN + steps + CLOSE
        (output / f"{which}.txt").write_text(script)
        run = subprocess.run([app / "bin/flow", "--project", project, "--fps", "60"], cwd=app, env=env,
                             text=True, input=script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        (output / f"{which}.log").write_text(run.stdout)
        assert run.returncode == 0, run.stdout[-1600:]
        assert (output / f"{which}.png").read_bytes().startswith(b"\x89PNG")

    # The second object keeps the same square populated after the first
    # is removed. No change in the regular scene can account for the row.
    blank = call("create", template="blank", world="grid", include_image=False)
    add = call("patch", revision=blank["revision"], include_image=False, operations=[
        dict(op="add", slot=0, x=x, z=6, height=4, yaw=0, name=n)
        for x, n in ((9.5, "East marker"), (21.5, "Beacon"))])
    ident, beacon = add["added_ids"]
    before = square.read_bytes()
    unchanged = scene.read_bytes()
    change = call("patch", revision=add["revision"], include_image=False, operations=[dict(op="remove", id=ident)])
    token = change["snapshot"]
    assert token.endswith(".pxw") and scene.read_bytes() == unchanged
    after = square.read_bytes()
    assert after != before
    saved = {p.name: p.read_bytes() for p in (project / ".mcp-history").iterdir()}
    history = call("history", snapshot=token, revision=change["revision"])
    (output / "removed.json").write_text(json.dumps(history, indent=2) + "\n")
    row, = history["rows"]
    assert history["scope"] == "scene_and_recorded_squares"
    assert (row["field"], row["id"], row["from"], row["to"], row["frame"]) == ("square", ident, 1, 0, False), row
    assert f"#{ident}" in row["title"] and "East marker" in row["title"], row
    assert row["detail"].startswith("Removed") and "(950, 0, 600) cm" in row["detail"], row
    assert call("history", revision=change["revision"], snapshot=token, id=beacon)["total"] == 0
    # Swap in a valid older square while the tray is open. Its stamp
    # invalidates the displayed row before the next action.
    (library / "staged").write_bytes(before)
    try:
        studio("removed", """shot removed
tap 1051
wait 4
expect changes 1
none 1056
shot earlier
tap 1052
wait 4
expect changes 1
none 1034
none 1056
swap scene.world/0_0.pxs
until changes 0
wait 2
none 1034
none 1056
shot stale
""")
        assert square.read_bytes() == before
    finally:
        square.write_bytes(after)
    assert scene.read_bytes() == unchanged
    assert {p.name: p.read_bytes() for p in (project / ".mcp-history").iterdir()} == saved
    assert call("inspect")["revision"] == change["revision"]
    undo = call("revert", revision=change["revision"], snapshot=token, include_image=False)
    assert square.read_bytes() == before
    history = call("history", revision=undo["revision"], snapshot=undo["snapshot"])
    (output / "restored.json").write_text(json.dumps(history, indent=2) + "\n")
    added, = history["rows"]
    assert (added["id"], added["from"], added["to"], added["frame"]) == (ident, 0, 1, False), added
    assert added["title"] == row["title"] and added["detail"].startswith("Added"), added
    studio("restored", "shot restored\n")
    assert scene.read_bytes() == unchanged and square.read_bytes() == before
    assert call("inspect")["revision"] == undo["revision"]
    print("PASS Studio square History, stale invalidation and reopen", ident, row["detail"], added["detail"])


def run(sdk, scratch, output):
    sys.path.insert(0, str(sdk / "tools"))
    from test_project_mcp import Stdio
    library = scratch / "library"
    library.mkdir()
    output.mkdir()
    env = dict(PARALLAX_HOME=str(scratch / "home"), PARALLAX_PROJECTS=str(library), PARALLAX_SKIP_WELCOME="1",
               HOME=str(scratch), TMPDIR=str(scratch), XDG_DATA_HOME=str(scratch / "data"),
               XDG_CONFIG_HOME=str(scratch / "config"), XDG_CACHE_HOME=str(scratch / "cache"),
               __GL_SHADER_DISK_CACHE_PATH=str(scratch), SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy",
               BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1", BLOOD_NO_VERDICT_CACHE="1",
               BLOOD_CACHE_DIR=str(scratch / "blood"))
    with patch.dict(os.environ, env):
        app = scratch / "app"
        build(sdk, app)
        case = unittest.TestCase()
        try:
            check(Stdio(case, library), app, output, library)
        finally:
            case.doCleanups()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--sdk", type=Path, default=Path(__file__).resolve().parents[1])
    options = parser.parse_args()
    with TemporaryDirectory() as tmp:
        run(options.sdk.resolve(), Path(tmp), options.output.resolve() if options.output else Path(tmp) / "shots")
