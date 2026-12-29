"""Build a standalone Blood crowd caller and compare native and Wasm snapshots."""
import argparse
import ctypes as ct
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TICKS = 6000
RESUMES = [30, 694, 700, 2670, 3050, 5621]
# Tick 700 checkpoints from the original 64- and 144-agent builds, with the gate clearing.
ORIGINAL = {64: {1: "f59e8ac2c995716dfda0d7b832c2bc702a2b4bfb251c2101b3d42e140b69df8e",
                 42: "a448f7ac0ddb03ffbc5bb1d0abe1863ed93f0d8c88bbf257c25a9eb1c32b2ecc"},
            144: {1: "52b3be58eb9f4438a6a00ca51ec06dd52c2c722cdd5ba7a875756bb65d6a8d02",
                  42: "f7afa36f7f96b3bce015d245f3d46e61dbbfa47ee426945a7a738d9685b73f03"}}


def build(folder):
    version = re.search(r'toolchain:\s*"([^"]+)"', (ROOT / "workspace.blood").read_text()).group(1)
    (folder / "workspace.blood").write_text(
        'Workspace { members: ["engine", "crossing"], toolchain: "' + version + '" }\n')
    for name, source in (("engine", ROOT / "engine"), ("crossing", HERE)):
        (folder / name).mkdir()
        for file in source.glob("*.blood"):
            shutil.copyfile(file, folder / name / file.name)
    blood = os.environ.get("BLOOD", "blood")
    if os.sep in blood:
        blood = str(Path(blood).resolve())
    compiler = subprocess.check_output([blood, "--version"], cwd=folder, text=True).strip()
    for filename, flags in (("crossing.so", []), ("crossing.wasm", ["--target", "wasm32-unknown-unknown"])):
        subprocess.run([blood, "build", "crossing", "--release", "--emit", "cdylib", *flags, "-o", filename],
                       cwd=folder, timeout=150, check=True)
    return compiler


def native(folder):
    api = ct.CDLL(str(folder / "crossing.so"))
    pointer, word = ct.c_void_p, ct.c_uint32
    for name in ("px_save", "px_load"):
        getattr(api, name).argtypes = pointer, pointer, ct.c_size_t
    for name in ("px_reset", "px_reset_busy", "px_reset_full", "px_step", "px_stat"):
        getattr(api, name).argtypes = pointer, word
    for name in ("px_agent", "px_wall"):
        fn = getattr(api, name)
        fn.argtypes = pointer, word, word
        fn.restype = ct.c_float
    return api


def trace(api, seed, mode, file, count):
    size = 68 + 32 * count
    state, restored = [ct.create_string_buffer(api.px_size()) for _ in range(2)]
    data, other = [ct.create_string_buffer(size) for _ in range(2)]
    resets = {64: api.px_reset, 144: api.px_reset_busy, 192: api.px_reset_full}
    reset = resets[count]
    other_resets = [fn for n, fn in resets.items() if n != count]
    assert reset(state, seed) == 1 and api.px_stat(state, 1) == count
    assert api.px_step(state, 2) == 0 and api.px_stat(state, 0) == 0
    assert api.px_save(state, data, size - 1) == 0 and not any(data.raw)
    active = False
    with file.open("wb") as stream:
        for tick in range(TICKS + 1):
            gate = mode == "open" or mode == "toggle" and not 696 <= tick <= 3000
            if tick:
                assert api.px_step(state, gate) == 1
                if active:
                    assert api.px_step(restored, gate) == 1
            assert api.px_save(state, data, size) == size
            stream.write(data.raw)
            if tick in RESUMES:
                other_reset = other_resets[RESUMES.index(tick) % 2]
                assert other_reset(restored, seed + 1) == 1
                assert api.px_load(restored, data, size) == 1
                assert api.px_stat(restored, 1) == count
                assert api.px_load(restored, data, size - 1) == 0
                other.raw = data.raw
                other[76] = (other[76][0] ^ 8)
                assert api.px_load(restored, other, size) == 0
                active = True
            if active:
                assert api.px_save(restored, other, size) == size
                assert data.raw == other.raw, (seed, mode, tick)
    return [api.px_stat(state, k) for k in range(13)]


def run(folder, out, stress):
    version = build(folder)
    api = native(folder)
    for name in ("crossing.wasm", "crossing.so"):
        shutil.copyfile(folder / name, out / name)
    wasm = (folder / "crossing.wasm").read_bytes()
    report = dict(compiler=version, wasm_sha256=sha256(wasm).hexdigest(), wasm_bytes=len(wasm),
                  state_bytes=api.px_size(), save_bytes=api.px_limit(), ticks=TICKS, resume_ticks=RESUMES, runs=[])
    assert api.px_limit() == 68 + 32 * 192
    for count, seed in ((64, 1), (64, 42), (144, 1), (144, 42), (192, 1), (192, 42)):
        for mode in ("open", "closed", "toggle"):
            raw = folder / "native.bin"
            size = 68 + 32 * count
            expected = trace(api, seed, mode, raw, count)
            command = ["node", HERE / "check.cjs", folder, str(seed), mode, str(TICKS), json.dumps(RESUMES), str(count)]
            metrics = json.loads(subprocess.check_output(command, timeout=90))
            assert metrics["final"] == expected
            print(count, seed, mode, metrics, flush=True)
            report["runs"].append(dict(agents=count, save_bytes=size, seed=seed, mode=mode, **metrics))
            if mode == "toggle":
                with raw.open("rb") as stream:
                    stream.seek(700 * size)
                    name = {64: "closing", 144: "busy-closing", 192: "full-closing"}[count]
                    saved = stream.read(size)
                    if count in ORIGINAL:
                        assert sha256(saved).hexdigest() == ORIGINAL[count][seed]
                    (out / f"{name}-{seed}.pxcrowd").write_bytes(saved)
    if stress:
        report["stress"] = json.loads(subprocess.check_output(
            ["node", HERE / "check.cjs", folder, "stress"], timeout=300))
        report["busy_stress"] = json.loads(subprocess.check_output(
            ["node", HERE / "check.cjs", folder, "stress", "144"], timeout=300))
        report["full_stress"] = json.loads(subprocess.check_output(
            ["node", HERE / "check.cjs", folder, "stress", "192"], timeout=300))
        for count, name in ((144, "busy_stress"), (192, "full_stress")):
            for mode, result in report[name].items():
                if result["late"]:
                    print(f"{count}-person", mode, "missed the 6,000-tick first-arrival target", result["late"])
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Matched {len(report['runs'])} native and Wasm runs at {TICKS + 1} states each.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_folder", type=Path)
    parser.add_argument("--stress", action="store_true", help="Also exercise 80 seeds with all three gate schedules.")
    options = parser.parse_args()
    output = options.new_folder.resolve()
    output.mkdir()
    with TemporaryDirectory() as directory:
        run(Path(directory), output, options.stress)
