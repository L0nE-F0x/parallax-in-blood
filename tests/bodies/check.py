"""Build the boxes consumer against the public engine package in isolation."""
import argparse
import ctypes as C
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
from struct import unpack_from
import subprocess
from time import perf_counter
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def build(folder):
    folder.mkdir(parents=True, exist_ok=True)
    blood = os.environ.get("BLOOD", "blood")
    if os.sep in blood:
        blood = str(Path(blood).resolve())
    release = re.search(r'toolchain:\s*"([^"]+)"', (ROOT / "workspace.blood").read_text())[1]
    with tempfile.TemporaryDirectory() as temp:
        workspace = Path(temp)
        (workspace / "workspace.blood").write_text(
            'Workspace { members: ["engine", "boxes"], toolchain: "' + release + '" }\n')
        for target, source in (("engine", ROOT / "engine"), ("boxes", HERE)):
            (workspace / target).mkdir()
            for file in source.glob("*.blood"):
                shutil.copyfile(file, workspace / target / file.name)
        for output, flags in (("boxes.so", []), ("boxes.wasm", ["--target", "wasm32-unknown-unknown"])):
            subprocess.run([blood, "build", "boxes", *flags, "--release", "--emit", "cdylib", "-o", output],
                           cwd=workspace, check=True, timeout=150)
            shutil.copyfile(workspace / output, folder / output)


CASES = [
    dict(action="drop", wait=7200, duration=720, restore=[29, 59, 60, 7200, 7304, 7455]),
    dict(action="strike", wait=120, duration=720, restore=[31, 120, 121, 168, 270]),
]


class Player:
    def __init__(self, folder):
        self.dll = C.CDLL(str(folder.resolve() / "boxes.so"))
        self.dll.px_boxes_get.restype = C.c_float
        self.dll.px_boxes_push.argtypes = [C.c_void_p, C.c_uint, C.c_float, C.c_float, C.c_float]
        for name in ("px_boxes_save", "px_boxes_restore"):
            getattr(self.dll, name).argtypes = [C.c_void_p, C.c_void_p, C.c_size_t]
        size = self.dll.px_boxes_size()
        assert 0 < size < 4096
        self.world = C.create_string_buffer(size)
        self.buf = C.create_string_buffer(4096)
        assert self.dll.px_boxes_reset(self.world) == 1

    def save(self):
        n = self.dll.px_boxes_save(self.world, self.buf, len(self.buf))
        assert n == 68+156*self.dll.px_boxes_stat(self.world, 0)
        return self.buf[:n]

    def restore(self, state):
        return self.dll.px_boxes_restore(self.world, state, len(state))

    def step(self, case, tick):
        if tick == case["wait"] + 1:
            if case["action"] == "drop":
                assert self.dll.px_boxes_drop(self.world) == 1
                assert self.dll.px_boxes_drop(self.world) == 0
            else:
                assert self.dll.px_boxes_push(self.world, 12, 6, 0, 1) == 1
                assert self.dll.px_boxes_push(self.world, 12, 6, 0, 1) == 0
            assert self.dll.px_boxes_stat(self.world, 3) == 0
        assert self.dll.px_boxes_step(self.world) == 1
        assert self.dll.px_boxes_stat(self.world, 1) == tick


def native(folder, case):
    player = Player(folder)
    api, w = player.dll, player.world
    start = player.save()
    short = C.create_string_buffer(b"keep")
    assert not api.px_boxes_save(w, short, len(short)) and short[:4] == b"keep"
    assert not player.restore(start[:-1]) and not player.restore(start[:90]+b"\xff"+start[91:])
    for impact in ((0, 1, 0, 0), (1, 2, 0, 0), (12, 6.6, 0, 0), (13, 0, float("nan"), 0)):
        assert not api.px_boxes_push(w, *impact)
    assert start == player.save()
    wait = case["wait"]
    peak = height_error = drift = 0
    worst_floor = 100
    settle = resting = resumed = None
    trace = bytearray()
    step_cost = []
    max_angle = 0
    for tick in range(1, wait + case["duration"] + 1):
        begin = perf_counter()
        player.step(case, tick)
        step_cost.append((perf_counter()-begin)*1000)
        state = player.save()
        if resumed:
            resumed.step(case, tick)
            assert state == resumed.save(), ("resume", tick)
        if tick in case["restore"]:
            resumed = Player(folder)
            assert resumed.restore(state) == 1 and resumed.save() == state
        # Every sleeping state still has its own header and checksum. Verify
        # the body bytes are identical to tick 120 before eliding these.
        if tick == 120:
            resting = state[64:-4]
        if 120 < tick <= wait:
            assert resting == state[64:-4]
            trace.extend(state[:64]+state[-4:])
            continue
        trace.extend(state)
        count = api.px_boxes_stat(w, 0)
        sleeping = api.px_boxes_stat(w, 3)
        assert count == (11 if tick > wait and case["action"] == "drop" else 12)
        peak = max(peak, unpack_from("<d", state, 56)[0])
        above = 0
        for index in range(count-5, count):
            ident, *data = unpack_from("<I19d", state, 64+index*156)
            x, y, z, sx, sy, sz, qx, qy, qz, qw = data[:10]
            assert ident == 15+index-count and api.px_boxes_get(w, index, 0) == ident
            assert all(api.px_boxes_get(w, index, j+1) == C.c_float(data[j]).value for j in range(10))
            assert abs(qx*qx+qy*qy+qz*qz+qw*qw-1) < 1e-9
            assert api.px_boxes_get(w, index, 12) == int(sleeping > 0)
            # Reconstruct the oriented cube's lowest point from row Y.
            bottom = y-abs(qx*qy+qz*qw)*sx-abs(.5-qx*qx-qz*qz)*sy-abs(qy*qz-qx*qw)*sz
            worst_floor = min(worst_floor, bottom)
            assert bottom > -.005 and abs(x) < 11 and abs(z) < 11, (tick, ident, x, bottom, z)
            if tick <= wait:
                drift = max(drift, math.hypot(x, z))
                height_error = max(height_error, abs(y-(1.22+ident-10)))
            else:
                above += y > 1.1
                max_angle = max(max_angle, 2*math.degrees(math.acos(min(1, abs(qw)))))
        if tick == 120:
            assert sleeping == 5 and api.px_boxes_stat(w, 2) >= 5
            assert drift < .001 and height_error < .001
        if tick > wait and sleeping and settle is None:
            settle = tick-wait
    assert settle and sleeping == 5 and above <= 1 and y < .51 and max_angle > 65
    assert (x < -3 if case["action"] == "drop" else x > 3)
    (folder / (case["action"]+".trace")).write_bytes(trace)
    costs = sorted(step_cost[-case["duration"]:])
    print(json.dumps(dict(**case, sha256=sha256(trace).hexdigest(), tick=tick, settled_after=settle,
                          max_horizontal_m=drift, height_error_m=height_error, top_final_m=[x,y,z],
                          worst_overlap_m=peak, floor_min_m=worst_floor, max_turn_deg=max_angle,
                          post_action_ms=[costs[len(costs)//2], costs[int(.95*len(costs))], costs[-1]])),
          flush=True)


def verify(folder):
    build(folder)
    for case in CASES:
        native(folder, case)
    subprocess.run(["node", HERE / "check.cjs", folder, json.dumps(CASES)], check=True, timeout=120)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", type=Path, help="Build the native and Wasm libraries here without running.")
    parser.add_argument("--proof", type=Path, help="Keep the libraries and byte traces in this new directory.")
    args = parser.parse_args()
    if args.build:
        build(args.build)
    elif args.proof:
        args.proof.mkdir()
        verify(args.proof)
    else:
        with tempfile.TemporaryDirectory() as scratch:
            verify(Path(scratch))
