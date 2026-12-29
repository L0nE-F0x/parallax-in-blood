"""A bounded, music-free replay of the native effect and voice mixer."""
import array
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

if __package__:
    from . import game_tools, project_mcp as pm, sounds
else:
    import game_tools
    import project_mcp as pm
    import sounds

CUES = (*sounds.CUES, "spark", "message", "clock")
TICKS = 360
BUDGET = 32 << 20
REBUILD = "Rebuild bin/parallax and bin/play from the same SDK."
INVALID = "The audio preview disagrees with its replay. " + REBUILD


def _stage(project, folder, cue, sound_root):
    """Stage authenticated project WAVs only, in a private, link-free directory."""
    listed, cues = sounds.listing({**({"sounds": project.sounds} if project.sounds else {}), "cues": project.cues})
    if cue:
        cues = {name: ident for name, ident in cues.items() if name == cue}
    wanted = set(cues.values())
    if not cue:
        wanted.update(n for n, _, action in sounds.named(project.scene.encode(gameplay=True)) if action in ("play", "loop"))
    remaining = BUDGET
    files = []
    (folder / "sounds").mkdir()
    for row in listed:
        if row["id"] not in wanted or row["kind"] == "music":
            continue
        try:
            file = pm.resource(sound_root, row["file"], ".wav")
            size = pm.regular(file, sounds.FILE_LIMIT).st_size
        except FileNotFoundError:
            # Preserve the reference. A missing cue falls back to the native
            # effect, a missing sound requested by a rule stays silent.
            continue
        pm.check(size <= remaining, "Replay audio exceeds 32 MiB of effects and voices. Select one cue.")
        remaining -= size
        files.append((row, file, size))
    for row, file, size in files:
        raw = pm.read(file, size)
        sounds.verify(row, raw)
        (folder / row["file"]).write_bytes(raw)
    doc = {"cues": cues}
    if files:
        doc["sounds"] = [{k: v for k, v in row.items() if k != "original"} for row, _, _ in files]
    (folder / "parallax.json").write_text(json.dumps(doc), encoding="ascii")


def _check_meters(report, samples, first, count):
    frames = count * 200
    channels = report.get("stereo")
    pm.check(isinstance(channels, list) and len(channels) == 2, INVALID)
    clipped = 0
    for side, row in enumerate(channels):
        stream = samples[side::2]
        rms = math.sqrt(sum(x*x for x in stream) / frames)
        pm.check(isinstance(row, dict) and row.get("peak_pcm") == max(map(abs, stream))
                 and type(row.get("rms_pcm")) in (int, float) and math.isclose(row["rms_pcm"], rms)
                 and type(row.get("clipped")) is int
                 and 0 <= row["clipped"] <= sum(abs(x) == 32767 for x in stream), INVALID)
        clipped += row["clipped"]
    pm.check(report.get("clipped") == clipped, INVALID)
    at = report.get("first_clip_frame")
    if clipped:
        pm.check(type(at) is int and 0 <= at < frames and report.get("first_clip_tick") == first + at // 200
                 and max(abs(samples[2*at]), abs(samples[2*at+1])) == 32767, INVALID)
    else:
        pm.check(at is None and "first_clip_tick" not in report, INVALID)
    overlap = report.get("overlap_ticks")
    pm.check(type(overlap) is int and 0 <= overlap <= count, INVALID)
    quiet = 0
    for name in ("builtin", "files"):
        bus = report.get(name)
        pm.check(isinstance(bus, dict) and type(bus.get("rms")) in (int, float) and 0 <= bus["rms"] < math.inf
                 and type(bus.get("quiet_ticks")) is int and 0 <= bus["quiet_ticks"] <= overlap, INVALID)
        quiet += bus["quiet_ticks"]
        tick = bus.get("first_quiet_tick")
        if bus["quiet_ticks"]:
            pm.check(type(tick) is int and first <= tick <= first + count - bus["quiet_ticks"], INVALID)
        else:
            pm.check(tick is None, INVALID)
    pm.check(quiet <= overlap, INVALID)


def _measure(report, wav, first, count):
    """Check both sides of the private pipe, including the frame clock."""
    frames = count * 200
    pm.check(len(wav) == 44 + frames * 4 and wav[:44] == sounds.header(24000, 2, frames * 4)
             and report.get("music") is False and report.get("frames") == frames
             and report.get("rate") == 24000 and report.get("channels") == 2 and report.get("block_frames") == 256, INVALID)
    samples = array.array("h", wav[44:])
    if sys.byteorder == "big":
        samples.byteswap()
    _check_meters(report, samples, first, count)
    peak = max(map(abs, samples))
    peak_frame = next((i // 2 for i, v in enumerate(samples) if peak and abs(v) == peak), None)
    onset = next((i // 2 for i, v in enumerate(samples) if abs(v) > 33), None)
    pm.check(report.get("peak_pcm") == peak and report.get("silent") is (peak == 0)
             and report.get("peak_frame") == peak_frame and report.get("onset_frame") == onset, INVALID)
    for mark, frame in (("onset_tick", onset), ("peak_tick", peak_frame)):
        pm.check(report.get(mark) == (first + frame // 200 if frame is not None else None), INVALID)
    report["peak_db"] = round(20 * math.log10(peak / 32768), 2) if peak else None
    report.update(bytes=len(wav), sha256=hashlib.sha256(wav).hexdigest())
    if onset is not None:
        report["onset_ms"] = round(onset / 24, 3)


def _events(report, project, first, count, cue):
    for key in ("requests", "muted", "unavailable", "deferred", "carried_voices", "layers_dropped", "effects_replaced",
                "voices_interrupted", "clipped", "full_event_ticks"):
        pm.check(type(report.get(key)) is int and report[key] >= 0, INVALID)
    pm.check(report["full_event_ticks"] <= count and report["clipped"] <= report["frames"] * 2
             and type(report.get("peak_before_clamp")) in (float, int) and 0 <= report["peak_before_clamp"] < math.inf, INVALID)
    rows = report.get("events")
    pm.check(isinstance(rows, list) and len(rows) == min(24, report["requests"])
             and report.get("events_more", 0) == report["requests"] - len(rows), INVALID)
    names = {item["id"]: item.get("name") for item in project.scene.instances}
    clips = {s["id"]: s["name"] for s in project.sounds if s["kind"] != "music"}
    previous = first
    for item in rows:
        pm.check(isinstance(item, dict) and type(item.get("tick")) is int
                 and previous <= item["tick"] < first + count and item["tick"] <= report["run_ticks"]
                 and item.get("event") in (*CUES, "play", "play_at", "stop", "loop", "loop_end")
                 and (not cue or item["event"] == cue) and isinstance(item.get("result"), str), INVALID)
        previous = item["tick"]
        due = (previous - first) * 200
        at = (previous * 200 + 255) // 256 * 256 - first * 200
        pm.check(item.get("mix_frame") == at and item.get("deferred", False) is (at >= count * 200), INVALID)
        item.update(frame=due, moment=str(previous))
        for source, labels, key in (("id", names, "name"), ("sound", clips, "sound_name")):
            if source in item:
                pm.check(type(item[source]) is int and item[source] >= 0, INVALID)
                if label := labels.get(item[source]):
                    item[key] = label
        if item.get("event") == "message":
            pm.check(type(item.get("text")) is int and 0 <= item["text"] < 32, INVALID)
            if text := project.scene.game.texts.get(item["text"]):
                item["message"] = text
        if item.get("id") in project.scene.game.components:
            item["role"] = project.scene.game.components[item["id"]]["role"]
    if report["silent"]:
        if report["deferred"] and report["deferred"] == report["requests"]:
            report["silence"] = "The first mix block starts after this window. Increase ticks."
        elif report["muted"]:
            report["silence"] = "Check muted cues and file volumes in project_sound."
        elif report["unavailable"]:
            report["silence"] = "A requested sound is missing or unavailable."
        elif not rows and not report["carried_voices"]:
            report["silence"] = "No matching sound was requested in this window."
        else:
            report["silence"] = "No nonzero samples. Check distance, leading silence and the duration of the window."


def preview(sdk, project, options, payload, path, seed, truth, *, sound_root=None):
    """Return the staged replay's report and WAV.

    Project.stage copies scene and models but leaves imports in the original
    project. The server supplies that trusted root here, outside client options.
    The staged, revision-pinned manifest still selects the hashes and volumes.
    """
    pm.nested("audio", pm.validate, options, pm.obj({
        "from": pm.integer(0, game_tools.MAX_TICKS), "ticks": pm.integer(1, TICKS), "cue": pm.choice(*CUES),
    }))
    pm.check(len(project.levels) == 1, "Audio preview needs one level. Give level and replay that level alone.")
    pm.check(not game_tools.own_code(project), "Audio preview supports data-only games.")
    pm.check(not pm.world_module().in_game(project), "Audio preview supports grid levels without a streamed world.")
    first, count, cue = options.get("from", 0), options.get("ticks", 120), options.get("cue")
    pm.check(first <= truth["ticks"], f"audio.from is beyond this run. The last tick is {truth['ticks']}.")
    program = sdk / "bin" / ("parallax" + pm.EXT)
    try:
        with tempfile.TemporaryDirectory(dir=Path(path).parent) as temp:
            folder = Path(temp).resolve()
            _stage(project, folder, cue, pm.directory(project.root if sound_root is None else sound_root))
            (folder / "game.bin").write_bytes(pm.read(payload, 65536))
            (folder / "plan.json").write_bytes(pm.read(path, 8 << 20))
            run = subprocess.run([program, "--replay-audio", folder, str(seed), str(first), str(count), cue or "all"],
                                 cwd=sdk, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    except subprocess.TimeoutExpired:
        raise ValueError("The audio preview exceeded 20 seconds. Select one cue or choose an earlier start.") from None
    except OSError:
        raise ValueError("The audio preview could not open its inputs or the native mixer. " + REBUILD) from None
    if run.returncode:
        why = pm.reason(run.stderr, sdk, folder)
        pm.check(False, "Cannot mix this replay. " + (why if why and len(why) < 250 else REBUILD))
    line, _, wav = run.stdout.partition(b"\n")
    pm.check(len(line) <= 32768, INVALID)
    try:
        report = json.loads(line)
    except ValueError:
        raise ValueError(INVALID) from None
    pm.check(isinstance(report, dict) and report.get("from") == first and report.get("ticks") == count
             and report.get("cue") == cue and report.get("seed") == seed
             and report.get("run_ticks") == truth["ticks"] and report.get("digest") == truth["digest"], INVALID)
    _measure(report, wav, first, count)
    _events(report, project, first, count, cue)
    return report, wav
