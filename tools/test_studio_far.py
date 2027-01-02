"""Edit the things of a large world in the real Studio while an agent changes the same world, on Linux.

make -j1 bin/parallax bin/play
python3 -IB tools/test_studio_far.py [NEW_EVIDENCE_DIRECTORY]
"""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

START = "wait 40\nexpect faults 0\n"
END = "expect faults 0\nexpect dirty 0\nquit\nwait 3\n"


def find(name):
    """Search selects the nearest thing with this model."""
    return f"ctrl F\nwait 3\ntype {name}\nwait 6\nkey Return\nwait 12\n"


def check(client, app, output, library):
    project = library / "Grove"

    def call(tool, **args):
        result = client.call(tool, project=project.name, **args)
        assert not result.get("isError"), str(result)[:700]
        return result["structuredContent"]

    def patched(*operations):
        return call("patch", revision=call("inspect")["revision"], include_image=False, large_world=True, operations=list(operations))

    def things():
        found = call("query", revision=call("inspect")["revision"], x=0, z=0, radius=120, limit=100)
        return {row["id"]: row for row in found["matches"] if "square" in row}

    def studio(which, steps, meanwhile=None, dies=False):
        """`meanwhile` runs as soon as the picture `now` is there. `dies` is for a script that ends without a chance to save."""
        env = dict(os.environ, PX_PLAY_SCRIPT="/dev/stdin", PX_PLAY_PROJECT=str(project), PX_PLAY_SHOTS=str(output), PX_PLAY_SIZE="1600x900")
        (output / f"{which}.txt").write_text(steps)
        failed = []

        def agent():
            try:
                for _ in range(600):
                    if (output / "now.png").is_file():
                        meanwhile()
                        return
                    time.sleep(.05)
                raise AssertionError("Studio never got there")
            except BaseException as error:
                failed.append(error)

        helper = threading.Thread(target=agent) if meanwhile else None
        if helper:
            helper.start()
        run = subprocess.run([app / "bin/flow", "--project", project, "--fps", "60"], cwd=app, env=env, text=True, input=steps,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        (output / f"{which}.log").write_text(run.stdout)
        if helper:
            helper.join()
            (output / "now.png").unlink(missing_ok=True)
        assert not failed, failed
        assert run.returncode == (9 if dies else 0), run.stdout[-1800:]
        return run.stdout

    call("create", template="game", world="grid", include_image=False)
    slot, kind = next((m["slot"], Path(m["model"]).stem) for m in call("inspect")["assets"] if "block" in m["model"])
    # A hill, so that the land is not flat below what is planted.
    ids = patched(dict(op="land", do="raise", x=12, z=-16, radius=24, height=5),
                  *(dict(op="add", slot=slot, x=x, z=z, height=2, yaw=0, name=f"T{x}", group="wood") for x, z in ((-12, -15), (-4, -15), (4, -15), (12, -15))))["added_ids"]

    # Move and turn, while an agent changes the same thing, removes another and adds one.
    before = things()
    mine = []

    def agent():
        row = before[mine[0]]
        others = [i for i in ids if i != mine[0]]
        patched(dict(op="edit", id=mine[0], height=7), dict(op="remove", id=others[0]), dict(op="edit", id=others[1], x=row["x"], z=row["z"] + 9))

    said = studio("look", START + find(kind) + "expect things 1\ntell far\nshot look\n" + END)
    mine.append(int(next(line for line in said.splitlines() if line.startswith("far is ")).split()[-1]))
    studio("together", START + find(kind) + f"""expect far {mine[0]}
key Right
wait 3
key 2
wait 3
expect undo 2
shot now
until world 3
wait 60
expect dirty 1
expect undo 2
shot together
ctrl S
wait 90
expect dirty 0
ctrl Z
wait 4
expect dirty 1
ctrl Z
wait 4
ctrl Y
wait 4
ctrl S
wait 90
""" + END, agent)
    after = things()
    was, row = before[mine[0]], after[mine[0]]
    assert (row["x"], row["yaw"], row["height"]) == (was["x"] + 1, 0, 7), row
    assert len(after) == 3 and sorted(r["height"] for r in after.values()) == [2, 2, 7], after

    # An unsaved edit of something that an agent takes out does not stop the rest from being saved.
    gone = mine[0]
    rest = [i for i in after if i != gone]
    studio("removed", START + find(kind) + f"""key Up
wait 3
key F8
wait 20
shot above
mods shift
stretch 1180 440 -580 -376
mods none
wait 6
expect things 3
key 4
wait 3
shot now
until world 2
wait 60
shot removed
ctrl S
wait 90
""" + END, lambda: patched(dict(op="remove", id=gone)))
    left = things()
    assert set(left) == set(rest) and all(left[i]["height"] > after[i]["height"] for i in rest), left

    # Plant, erase, undo, save and open again.
    studio("plants", START + find(kind) + """click 3643
wait 4
expect brush 2
expect things 0
hold 700 420
wait 3
motion 800 440
wait 3
motion 900 460
wait 3
lift 900 460
wait 4
expect dirty 1
expect undo 1
shot planted
ctrl Z
wait 4
expect world 2
ctrl Y
wait 4
chip Place
wait 3
at 1110 580
wait 4
expect undo 2
chip Erase
wait 3
field Brush
wait 2
ctrl A
type 1
key Return
wait 3
hold 1110 580
wait 3
lift 1110 580
wait 4
expect undo 3
shot erased
key Escape
wait 3
expect brush 0
ctrl S
wait 90
tell world
""" + END)
    planted = things()
    new = [row for i, row in planted.items() if i not in left]
    assert len(new) >= 3 and all(row["group"] == "wood" and -.2 * row["height"] - .01 <= row["y"] <= 0 for row in new), new
    said = studio("again", START + f"until world {len(planted)}\nshot again\n" + END)

    # Studio ends in the middle of the work, and an agent changes the same thing before Studio opens again.
    studio("killed", START + find(kind) + "expect things 1\ntell far\nkey Right\nwait 3\nkey Right\nwait 6\nexpect undo 2\nexpect draft 1\ndie\n", dies=True)
    said = (output / "killed.log").read_text()
    hit = int(next(line for line in said.splitlines() if line.startswith("far is ")).split()[-1])
    was = things()[hit]
    patched(dict(op="edit", id=hit, height=5))
    studio("recovered", START + """key F10
wait 60
expect dirty 1
shot recovered
ctrl S
wait 90
expect draft 0
""" + END)
    row = things()[hit]
    assert abs(row["x"] - was["x"] - 2) < .001 and row["height"] == 5 and len(things()) == len(planted), (was, row)

    # The agent changes the level itself too. Without edits in Studio, Follow shows both. With unsaved
    # edits of the level and of the large world, Combine brings the saved level in and nothing is lost.
    def gem(which=2):
        return next(row for row in call("inspect")["instances"] if row["id"] == which)

    start = gem()["x"]
    studio("follow", START + f"""click 3300
wait 3
click 1030
wait 3
expect following 1
shot now
until world {len(planted) - 1}
wait 90
expect external 0
expect dirty 0
shot followed
""" + END, lambda: patched(dict(op="edit", id=2, x=start - 1), dict(op="remove", id=hit)))
    third = gem(4)["x"]
    studio("combine", START + find("Gem 3") + "key Right\nwait 5\nexpect undo 1\n" + find(kind) + """expect things 1
tell far
key Right
wait 3
expect undo 2
shot now
until external 1
wait 30
expect dirty 1
ctrl S
wait 60
ctrl O
wait 5
shot asked
key Return
wait 60
expect dirty 1
shot combined
ctrl S
wait 90
""" + END, lambda: patched(dict(op="edit", id=2, x=start - 2)))
    moved = int(next(line for line in (output / "combine.log").read_text().splitlines() if line.startswith("far is ")).split()[-1])
    assert gem()["x"] == start - 2 and gem(4)["x"] == third + 1 and abs(things()[moved]["x"] - planted[moved]["x"] - 1) < .001, (gem(), gem(4), third, planted[moved], things()[moved])
    assert call("check", revision=call("inspect")["revision"])["ok"]
    print("PASS Studio edits a large world beside an agent:", len(before), "to", len(planted), "things")

    # Move the whole grove beyond Studio's 640 m view as the creator changes one tree.
    # A new marker in the original square tells the script when the index has changed.
    grove, marker = things(), []

    def relocate():
        marker.extend(patched(dict(op="transform", ids=list(grove), dx=1024),
                              dict(op="add", slot=slot, x=0, z=-12, height=2, yaw=0, name="Marker"))["added_ids"])

    log = studio("relocate", START + find(kind) + f"""expect things 1
tell far
key 4
wait 5
expect dirty 1
shot now
until world {len(grove) + 1}
wait 60
expect things 0
expect dirty 1
expect draft 1
shot moved-away
ctrl S
wait 90
expect draft 0
expect world {len(grove) + 1}
shot moved-saved
""" + END, relocate)
    tree = int(next(line for line in log.splitlines() if line.startswith("far is ")).split()[-1])
    assert "Another program removed" not in log and len(marker) == 1, (tree, marker)
    found = call("query", revision=call("inspect")["revision"], x=512, z=0, radius=700, limit=128)
    rows = [r for r in found["matches"] if "square" in r]
    ids = sorted(r["id"] for r in rows)
    assert ids == sorted([*grove, *marker]) and gone not in ids and hit not in ids, ids
    assert set(things()) == set(marker), things()
    for row in rows:
        if row["id"] in marker:
            continue
        prior = grove[row["id"]]
        height = round(prior["height"] * 100)
        if row["id"] == tree:
            height += max(1, (height + 10) // 20)
        assert abs(row["x"] - prior["x"] - 1024) < .001 and row["z"] == prior["z"], (prior, row)
        assert round(row["height"] * 100) == height, (prior, row)
    assert tree in grove and call("check", revision=call("inspect")["revision"])["ok"]
    print("PASS Studio kept the height edit on", tree, "after an agent moved", len(grove), "things 1024 m")

    # Another session left a draft. In this already-open editor, save a move
    # first, then recover the draft's height. F10 must not move the marker back.
    focused = START + find(kind) + f"expect things 1\nexpect far {marker[0]}\n"
    studio("interrupted-height", focused + "key 4\nwait 5\nexpect draft 1\ndie\n", dies=True)
    draft, = project.glob(".parallax-draft*")
    original = draft.read_bytes()

    def before_recovery():
        assert draft.read_bytes() == original
        row = things()[marker[0]]
        assert (row["x"], row["z"], row["height"]) == (1, -12, 2), row

    log = studio("open-recovery", focused + """key Right
wait 5
ctrl S
wait 90
expect dirty 0
expect draft 1
shot now
wait 90
key F10
wait 60
expect dirty 1
shot recovered-height
ctrl Z
wait 5
expect dirty 0
ctrl Y
wait 5
expect dirty 1
ctrl S
wait 90
expect draft 0
shot saved-height
""" + END, before_recovery)
    assert "Recovered unsaved edits" in log
    row, = things().values()
    assert row["id"] == marker[0] and (row["x"], row["z"], row["height"]) == (1, -12, 2.1), row
    assert not draft.exists() and call("check", revision=call("inspect")["revision"])["ok"]
    print("PASS F10 kept the saved move and recovered the earlier height across Undo, Redo and Save")

    # Hand-edit just one ID and rebuild the index as described in WORLD.md.
    # The many digits of the ID do not need a large or dense fixture.
    import project_mcp as pm
    import regions as rg
    high = 1_500_000_000
    with pm.lock(project, write=True):
        world = rg.Regions(project)
        changed = 0
        for key in world.files():
            region, _ = world.read(key)
            for item in region.items:
                if item["id"] == marker[0]:
                    item["id"] = high
                    rg.write(world.folder / rg.filename(key), region.encode())
                    changed += 1
        assert changed == 1
        world.rebuild()
        assert world.next_id == high + 1
    assert set(things()) == {high}

    def peer():
        # Force an index refresh and reserve the very next ID in a distant square.
        result = patched(dict(op="edit", id=high, height=3),
                         dict(op="add", slot=slot, x=1024, z=120, height=2, yaw=0, name="Distant"))
        assert result["added_ids"] == [high + 1], result["added_ids"]

    studio("permanent", START + find(kind) + f"""expect things 1
expect far {high}
key Right
wait 5
expect dirty 1
shot now
until world {len(grove) + 2}
wait 60
expect far {high}
shot permanent
key N
wait 6
expect far {high + 2}
expect dirty 1
shot temporary
ctrl Z
wait 6
expect dirty 1
ctrl Y
wait 6
ctrl S
wait 90
expect draft 0
expect world {len(grove) + 3}
shot permanent-pair
""" + END, peer)
    pair = things()
    assert set(pair) == {high, high + 2}, pair
    assert (pair[high]["x"], pair[high]["z"], pair[high]["height"]) == (2, -12, 3), pair
    assert pair[high + 2]["height"] == 3 and (pair[high + 2]["x"], pair[high + 2]["z"]) != (2, -12), pair
    assert call("check", revision=call("inspect")["revision"])["ok"]
    print("PASS Studio kept the peer's height, the local move and a distinct copy at high IDs")


def run(sdk, scratch, output, *, app=None):
    if str(sdk / "tools") not in sys.path:
        sys.path.insert(0, str(sdk / "tools"))
    from test_project_mcp import Stdio
    library = scratch / "library"
    library.mkdir()
    output.mkdir(parents=True)
    env = dict(PARALLAX_HOME=str(scratch / "home"), PARALLAX_PROJECTS=str(library), PARALLAX_SKIP_WELCOME="1",
               HOME=str(scratch), TMPDIR=str(scratch), XDG_DATA_HOME=str(scratch / "data"),
               XDG_CONFIG_HOME=str(scratch / "config"), XDG_CACHE_HOME=str(scratch / "cache"),
               __GL_SHADER_DISK_CACHE_PATH=str(scratch), SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy",
               BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1", BLOOD_NO_VERDICT_CACHE="1",
               BLOOD_CACHE_DIR=os.environ.get("BLOOD_CACHE_DIR") or str(scratch / "blood"))
    with patch.dict(os.environ, env):
        if app is None:
            app = scratch / "app"
            runpy.run_path(str(sdk / "tools/test_studio_squares.py"))["build"](sdk, app)
        # Saving goes through the tools for agents, which ask bin/play.
        if not (app / "bin/play").exists():
            shutil.copy2(sdk / "bin/play", app / "bin/play")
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
