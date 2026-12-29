"""Build a disposable independent cable consumer and compare actual traces.

BLOOD=/path/to/blood python3 -IB tests/cable/check.py NEW_FOLDER
"""
import argparse
import base64
import ctypes as ct
from hashlib import sha256
import json
from math import dist, isfinite
import os
from pathlib import Path
import re
import shutil
from statistics import mean
import subprocess
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PASSES = (1, 4, 8, 16, 24)
RESUME = (216, 360, 407, 555)
ROWS, STRIDE, COUNT = 720, 149, 17


def compile_consumer(folder):
    """Copy the public engine sources and consume them outside Parallax."""
    blood = os.environ.get("BLOOD", "blood")
    if os.sep in blood:
        blood = str(Path(blood).resolve())
    release = re.search(r'toolchain:\s*"([^"]+)"', (ROOT / "workspace.blood").read_text()).group(1)
    (folder / "workspace.blood").write_text(
        'Workspace { members: ["engine", "mooring"], toolchain: "' + release + '" }\n')
    for name, source in (("mooring", HERE), ("engine", ROOT / "engine")):
        (folder / name).mkdir()
        for file in source.glob("*.blood"):
            shutil.copyfile(file, folder / name / file.name)
    version = subprocess.check_output([blood, "--version"], text=True, cwd=folder).strip()
    print(version)
    for output, args in (("mooring.so", []), ("mooring.wasm", ["--target", "wasm32-unknown-unknown"])):
        subprocess.run([blood, "build", "mooring", *args, "--emit", "cdylib", "--release", "-o", output],
                       cwd=folder, check=True, timeout=150)
    return version


def check_trace(values, passes):
    """Recompute observables independently from the returned node positions."""
    rows = [values[i*STRIDE:(i+1)*STRIDE] for i in range(ROWS)]
    colliders = set()
    held = []
    for t, row in enumerate(rows, 1):
        assert all(isfinite(v) for v in row) and row[0] == t
        assert row[8] == passes*16 and row[9] == (passes+1)*33*2
        assert row[27] == passes and row[28] == 8
        points = [row[i:i+3] for i in range(29, 148, 7)]
        assert len(points) == COUNT
        pinned = t <= 360 or t >= 510
        assert row[35] == 1 and row[147] == pinned and row[6] == (t == 361)
        span = dist(points[0], points[-1])
        excess = max(0, span-row[12]) if pinned else 0
        stretch = max([0] + [dist(a, b)-row[12]/16 for a, b in zip(points, points[1:])])
        assert max(abs(a-b) for a, b in zip((span, excess, stretch), row[1:4])) < 2e-6, (passes, t)
        if row[5]:
            colliders.add(int(row[14]))
        if row[2] > 0:
            held.append(t)
        # The rendered capsule, including its interior, clears the plane
        # and both colliders up to the reported finite-pass residual.
        gap = max(row[11]-p[1] for p in points)
        for j in (19, 23):
            center, radius = row[j:j+3], row[j+3]+row[11]
            for a, b in zip(points, points[1:]):
                delta = [y-x for x, y in zip(a, b)]
                length2 = sum(v*v for v in delta)
                dot = sum((y-x)*v for x, y, v in zip(a, center, delta))
                u = min(1, max(0, dot / length2)) if length2 else 0
                gap = max(gap, radius-dist(center, [x+u*v for x, v in zip(a, delta)]))
        assert abs(row[4] - max(0, gap)) < 2e-6, (t, row[4], gap)
    assert colliders == {0, 1, 2} and held == list(range(311, 361))
    assert max(row[4] for row in rows) < .001 and max(row[7] for row in rows) == 0
    # A cheaper solve can change the impact tick. The released end
    # must reach the floor before the moving pin picks it up again.
    assert min(r[142] for r in rows[360:509]) == rows[0][11]
    assert rows[-1][142] == rows[0][142]
    if passes == 16:
        assert rows[479][142] == rows[0][11]
    return dict(passes=passes, link_checks=int(rows[0][8]), sphere_checks=int(rows[0][9]),
                mean_stretch_first_240_m=mean(row[3] for row in rows[:240]),
                peak_stretch_first_240_m=max(row[3] for row in rows[:240]),
                peak_stretch_m=max(row[3] for row in rows), peak_penetration_m=max(row[4] for row in rows),
                peak_span_excess_m=max(row[2] for row in rows), over_span_ticks=len(held),
                sha256=sha256(bytes(values)).hexdigest())


def native(folder):
    api = ct.CDLL(str(folder / "mooring.so"))
    api.px_cable_frames.argtypes = (ct.c_uint32, ct.c_uint32, ct.POINTER(ct.c_float), ct.c_size_t)
    sizes = [api.px_cable_meta(i) for i in range(5)]
    assert sizes[:3] == [ROWS, STRIDE, COUNT] and sizes[4] == 836
    values = (ct.c_float * (ROWS*STRIDE))()
    for passes, resume, count in ((0, 0, len(values)), (16, ROWS, len(values)), (16, 0, len(values)-1)):
        assert api.px_cable_frames(passes, resume, values, count) == 0 and not any(values)
    metrics = []
    for passes in PASSES:
        assert api.px_cable_frames(passes, 0, values, len(values)) == ROWS
        metrics.append(check_trace(values, passes))
        whole = bytes(values)
        (folder / f"native-{passes}.f32").write_bytes(whole)
        if passes == 16:
            for at in RESUME:
                assert api.px_cable_frames(passes, at, values, len(values)) == ROWS
                assert whole == bytes(values), at
    assert metrics[-1]["mean_stretch_first_240_m"]*12 < metrics[0]["mean_stretch_first_240_m"]
    return dict(size_native=sizes[3], trace_floats=STRIDE, particles=COUNT, ticks=ROWS,
                resume_ticks=RESUME, settings=metrics)


def verify(folder, output):
    version = compile_consumer(folder)
    report = native(folder)
    report["compiler"] = version
    wasm = (folder / "mooring.wasm").read_bytes()
    template = (HERE / "viewer.html").read_text()
    assert template.count("PX_CABLE_MODULE") == 1
    page = template.replace("PX_CABLE_MODULE", base64.b64encode(wasm).decode("ascii"))
    (output / "Mooring.html").write_text(page)
    report["wasm_bytes"] = len(wasm)
    report["wasm_sha256"] = sha256(wasm).hexdigest()
    subprocess.run(["node", HERE / "check.cjs", folder, output, json.dumps(PASSES), json.dumps(RESUME)],
                   timeout=120, check=True)
    report["browser"] = json.loads((folder / "browser.json").read_text())
    shutil.copyfile(folder / "native-16.f32", output / "native-16.f32")
    (output / "Mooring.json").write_text(json.dumps(report, indent=2)+"\n")
    print(f"Native, Node and Chrome agree at {ROWS} ticks × {len(PASSES)} pass counts and {len(RESUME)} resumes.")
    print(output / "Mooring.html")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path, help="New output folder for a local viewer, frames and measured results")
    destination = cli.parse_args().output.resolve()
    destination.mkdir()
    with TemporaryDirectory() as temporary:
        verify(Path(temporary), destination)
