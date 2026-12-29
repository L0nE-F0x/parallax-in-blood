"""Exercise the public sweep API outside the engine workspace."""
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TICKS, STRIDE = 7680, 6
RESUME = [7199, 7282, 7340, 7440, 7460, 7610]


def build(folder):
    release = re.search(r'toolchain:\s*"([^"]+)"', (ROOT / "workspace.blood").read_text())[1]
    (folder / "workspace.blood").write_text(
        'Workspace { members: ["engine", "lift"], toolchain: "' + release + '" }\n')
    for target, source in (("engine", ROOT / "engine"), ("lift", HERE)):
        (folder / target).mkdir()
        for file in source.glob("*.blood"):
            shutil.copyfile(file, folder / target / file.name)
    blood = os.environ.get("BLOOD", "blood")
    if os.sep in blood:
        blood = str(Path(blood).resolve())
    for output, flags in (("lift.so", []), ("lift.wasm", ["--target", "wasm32-unknown-unknown"])):
        subprocess.run([blood, "build", "lift", *flags, "--release", "--emit", "cdylib", "-o", output],
                       cwd=folder, check=True, timeout=150)


def native(folder):
    dll = ctypes.CDLL(str(folder / "lift.so"))
    assert [dll.px_sweep_turn(v) for v in (0, 1)] == [12, 5]
    trace = dll.px_sweep_trace
    trace.argtypes = (ctypes.c_uint32, ctypes.c_float, ctypes.c_float,
                      ctypes.POINTER(ctypes.c_float), ctypes.c_size_t)
    data = (ctypes.c_float * (STRIDE*TICKS))()
    assert trace(0, 4, -580, data, len(data)-1) == 0 and not any(data)
    assert trace(0, 4, -580, data, len(data)) == TICKS
    rows = [data[i:i+STRIDE] for i in range(0, len(data), STRIDE)]
    for resume in RESUME:
        tail = (ctypes.c_float * (STRIDE*(TICKS-resume)))()
        assert trace(resume, *rows[resume-1][1:3], tail, len(tail)) == TICKS-resume
        assert bytes(data)[resume*STRIDE*4:] == bytes(tail)
    # Recompute the known surface path and incoming momentum independently.
    prev_y, prev_v = 4, -580
    for index, (tick, y, v, collider, fraction, impulse) in enumerate(rows, 1):
        assert tick == index and 0 <= fraction <= 1
        free_v = prev_v - 9.81/120
        assert abs(2*(v-free_v)-impulse) < .001
        # The abrupt lift stop sends the box briefly airborne. It must
        # return under gravity before the platform disappears.
        target = 1.5+min(128, max(0, index-7200))/128 if index <= 7440 else 0
        if prev_y+free_v/120 <= target:
            assert collider == (18 if index <= 7440 else 7) and y == target, rows[max(0,index-3):index+2]
            assert v == (120/128 if 7200 < index <= 7328 else 0)
        else:
            assert collider == 0 and impulse == 0 and y > target
        assert abs(prev_y + fraction*free_v/120 + (1-fraction)*v/120 - y) < 1e-5
        prev_y, prev_v = y, v
    assert rows[7328][3] == 0 and rows[7439][3] == 18
    assert rows[7440][3] == 0 and rows[-1][3] == 7
    landing = next(int(t) for t, _, _, c, _, _ in rows if c == 7)
    (folder / "native.f32").write_bytes(bytes(data))
    print(json.dumps(dict(ticks=TICKS, first_hit_fraction=rows[0][4], first_impulse_ns=rows[0][5],
                          support_removed=7441, floor_hit=landing, resume=RESUME,
                          sha256=sha256(bytes(data)).hexdigest())), flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as scratch:
        directory = Path(scratch)
        build(directory)
        native(directory)
        subprocess.run(["node", HERE / "check.cjs", directory, json.dumps(RESUME)], timeout=90, check=True)
