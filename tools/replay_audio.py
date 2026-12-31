"""A bounded replay of the native mixer: the final mix, or one cue alone."""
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
MUSIC = 128 << 20
REBUILD = "Rebuild bin/parallax and bin/play from the same SDK."
INVALID = "The audio preview disagrees with its replay. " + REBUILD


def _stage(project, folder, cue, sound_root):
    """Stage authenticated project WAVs only, in a private, link-free directory."""
    listed, cues = sounds.listing({**({"sounds": project.sounds} if project.sounds else {}), "cues": project.cues})
    if cue:
        cues = {name: ident for name, ident in cues.items() if name == cue}
    wanted = set(cues.values())
    if not cue:
        wanted.update(n for n, _, action in sounds.named(project.scene.encode(gameplay=True)) if action != "stop")
        # Own code can play any of them, and nobody can tell which from its text.
        wanted.update(row["id"] for row in listed if game_tools.own_code(project))
    remaining = {False: BUDGET, True: MUSIC}
    files = []
    (folder / "sounds").mkdir()
    for row in listed:
        music = row["kind"] == "music"
        if row["id"] not in wanted:
            continue
        try:
            file = pm.resource(sound_root, row["file"], ".wav")
            size = pm.regular(file, sounds.FILE_LIMIT).st_size
        except FileNotFoundError:
            # Preserve the reference. A missing cue falls back to the native
            # effect, a missing sound requested by a rule stays silent.
            continue
        pm.check(size <= remaining[music], "Replay music exceeds 128 MiB. Select one cue." if music else "Replay audio exceeds 32 MiB of effects and voices. Select one cue.")
        remaining[music] -= size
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
    frames = count * 400
    channels = report.get("stereo")
    pm.check(isinstance(channels, list) and len(channels) == 2, INVALID)
    for side, row in enumerate(channels):
        stream = samples[side::2]
        rms = math.sqrt(sum(x*x for x in stream) / frames)
        pm.check(isinstance(row, dict) and row.get("peak_pcm") == max(map(abs, stream))
                 and type(row.get("rms_pcm")) in (int, float) and math.isclose(row["rms_pcm"], rms), INVALID)
    down, blocks, tick = report.get("limited_db"), report.get("limited_blocks"), report.get("first_limited_tick")
    pm.check(type(down) in (int, float) and -math.inf < down <= 0 and type(blocks) is int and 0 <= blocks <= frames // 512 + 2, INVALID)
    pm.check((type(tick) is int and first <= tick < first + count and down < 0) if blocks else (tick is None and down == 0), INVALID)
    report["limited_db"] = round(down, 2)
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


def _parts(report, first, count, cue):
    """How loud music, effects, voices and ambience are, and whether anybody understands the voice."""
    parts, blocks, covered = report.get("parts"), report.get("voice_blocks"), report.get("voice_covered")
    pm.check(isinstance(parts, dict) and list(parts) == ["music", "effects", "voices", "ambience"]
             and all(type(v) in (int, float) and 0 <= v < math.inf for v in parts.values())
             and report.get("music") is (parts["music"] > 0) and not (cue and (parts["music"] or parts["ambience"] or blocks))
             and type(blocks) is int and type(covered) is int and 0 <= covered <= blocks <= count * 400 // 512 + 2, INVALID)
    tick = report.get("first_covered_tick")
    pm.check(type(tick) is int and first <= tick < first + count if covered else tick is None, INVALID)
    report["parts"] = {name: round(20 * math.log10(v), 1) if v > 1e-6 else None for name, v in parts.items()}


def _measure(report, wav, first, count):
    """Check both sides of the private pipe, including the frame clock."""
    frames = count * 400
    pm.check(len(wav) == 44 + frames * 4 and wav[:44] == sounds.header(48000, 2, frames * 4)
             and report.get("frames") == frames
             and report.get("rate") == 48000 and report.get("channels") == 2 and report.get("block_frames") == 512, INVALID)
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
        pm.check(report.get(mark) == (first + frame // 400 if frame is not None else None), INVALID)
    report["peak_db"] = round(20 * math.log10(peak / 32768), 2) if peak else None
    report.update(bytes=len(wav), sha256=hashlib.sha256(wav).hexdigest())
    if onset is not None:
        report["onset_ms"] = round(onset / 48, 3)


def _events(report, project, first, count, cue):
    for key in ("requests", "muted", "unavailable", "deferred", "carried_voices", "layers_dropped", "effects_replaced",
                "voices_interrupted", "full_event_ticks"):
        pm.check(type(report.get(key)) is int and report[key] >= 0, INVALID)
    pm.check(report["full_event_ticks"] <= count
             and type(report.get("peak_before_limit")) in (float, int) and 0 <= report["peak_before_limit"] < math.inf, INVALID)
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
        due = (previous - first) * 400
        at = (previous * 400 + 511) // 512 * 512 - first * 400
        pm.check(item.get("mix_frame") == at and item.get("deferred", False) is (at >= count * 400), INVALID)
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
    first, count, cue = options.get("from", 0), options.get("ticks", 120), options.get("cue")
    pm.check(first <= truth["ticks"], f"audio.from is beyond this run. The last tick is {truth['ticks']}.")
    # The squares stay where they are. The payload pins the hash of their index.
    world = [str(p := Path(w.partition("=")[2]).resolve().parent), Path(w.partition("=")[2]).name] if (w := next(iter(pm.world_module().folders(project)[1:]), "")) else []
    program = sdk / "bin" / ("parallax" + pm.EXT)
    try:
        with tempfile.TemporaryDirectory(dir=Path(path).parent) as temp:
            folder = Path(temp).resolve()
            _stage(project, folder, cue, pm.directory(project.root if sound_root is None else sound_root))
            (folder / "game.bin").write_bytes(pm.read(payload, 65536))
            pm.code_module().stage(project.root, folder)    # its hash names the program that was built
            (folder / "plan.json").write_bytes(pm.read(path, 8 << 20))
            run = subprocess.run([program, "--replay-audio", folder, str(seed), str(first), str(count), cue or "all", *world],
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
    _parts(report, first, count, cue)
    _events(report, project, first, count, cue)
    return report, wav
