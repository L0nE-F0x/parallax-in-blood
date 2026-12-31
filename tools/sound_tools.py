"""project_sound: sound files of a game, and what project_check and the exports need to know about them.

One sound from anywhere on this computer into a project, as Studio does it, with one line of JSON as the answer:

    python3 -I -B tools/sound_tools.py PROJECT FILE --kind effect [--name NAME]
    python3 -I -B tools/sound_tools.py PROJECT FILE --id 3        a new file for sound 3
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

if __package__:
    from . import game_tools, project_mcp as pm, sounds
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import game_tools
    import project_mcp as pm
    import sounds

check = pm.check
RIGHTS = ".rights.json"      # beside the sound that it speaks of
USUAL = 60


def measured(sdk, path, kind):
    """What bin/sound hears, or nothing in an SDK without it."""
    try:
        run = subprocess.run([sdk / "bin" / ("sound" + pm.EXT), path, kind], cwd=sdk, timeout=60, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return json.loads(run.stdout) if not run.returncode else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def advice(kind, seen):
    """One sentence for each thing that a person would hear at once."""
    said = []
    if seen.get("loudness_db", 0) is None:
        said.append("The file is silent.")
    if kind != "music" and seen.get("silence_start_ms", 0) > 80:
        said.append(f"It starts with {seen['silence_start_ms']} ms of silence, so it will sound late. Cut that.")
    if seen.get("clipped", 0) > seen.get("seconds", 0) * 20:
        said.append(f"{seen['clipped']} samples are at full scale. It may be distorted.")
    if kind == "music" and seen.get("loop_jump", 0) > 5:
        said.append("Music repeats, and the end does not meet the start. It may click there.")
    return " ".join(said)


def users(project):
    """Who names a sound: {id: ["cue open", "rule 3 of level 2"]}"""
    found, several = {}, len(project.levels) > 1
    for cue, ident in sounds.listing(project.doc)[1].items():
        found.setdefault(ident, []).append(f"cue {cue}")
    for n, raw in enumerate(project.raws, 1):
        for ident, what, _ in sounds.named(raw):
            found.setdefault(ident, []).append(what + (f" of level {n}" if several else ""))
    return found


def size_of(root, staged, file):
    path = next((p for p in (staged.root / file, root / file) if os.path.lexists(p)), None)
    check(path, f"{file} is missing in this project. Import the sound again.")
    return pm.regular(path, sounds.FILE_LIMIT).st_size


def make(sdk, root, staged, rows, item, taken):
    """Render into the staging transaction. The short file stem records the recipe."""
    preset, pitch, ms, seed = item["preset"], item.get("pitch", 100), item.get("ms", 360), item.get("seed", 1)
    check(preset in sounds.EFFECTS and sounds.whole(pitch, 60, 160) and sounds.whole(ms, 60, 1600)
          and sounds.whole(seed, 1, 65535), "Expected an effect preset, pitch 60..160, ms 60..1600 and seed 1..65535.")
    try:
        result = subprocess.run([sdk / "bin" / ("sound" + pm.EXT), "--effect", preset, str(pitch), str(ms), str(seed)],
                                cwd=sdk, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError("Could not generate the effect. Check bin/sound and retry with the same revision.") from None
    wav = result.stdout
    check(not result.returncode and len(wav) == 44 + ms * 48 and wav[:44] == sounds.header(24000, 1, ms * 48),
          "Sound generation failed. Rebuild bin/sound from this kit. The project is unchanged.")
    recipe = dict(preset=preset, pitch=pitch, ms=ms, seed=seed)
    name = rows.get(item.get("id"), {}).get("name") or preset.capitalize()
    source = dict(kind="effect", file=f"fx1_{preset}_p{pitch}_d{ms}_s{seed}.wav", name=name)
    report = add(sdk, root, staged, rows, {**source, **item}, taken, ready=(wav, wav, None))
    return {**report, "recipe": recipe}


def change(sdk, root, staged, args):
    """Apply one action to the private copy. root is the saved project, which keeps every file that was ever listed."""
    game_tools.game_only(staged)
    action, given = args["action"], args.get("sounds", [])
    check(("cues" in args) == (action == "cues") and bool(given) == (action != "cues"),
          "cues takes cues, and the other actions take sounds.")
    rows, cues = sounds.listing(staged.doc)
    rows, cues = {row["id"]: dict(row) for row in rows}, dict(cues)
    needs = {"make": {"preset"}, "add": {"file", "kind"}, "change": {"id"}, "remove": {"id"}}.get(action, set())
    takes = needs | {"make": {"id", "name", "volume", "near", "far", "pitch", "ms", "seed"}, "add": {"id", "name", "volume", "near", "far", "sha256", "rights"}, "change": {"name", "volume", "kind", "near", "far"}}.get(action, set())
    for item in given:
        check(needs <= item.keys() <= takes, f"{action} needs {' and '.join(sorted(needs))} for each sound"
              + (f" and can take {', '.join(sorted(takes - needs))}" if takes - needs else "") + "."
              + (f" It does not take {', '.join(sorted(item.keys() - takes))}." if item.keys() - takes else ""))
    ids = [item["id"] for item in given if "id" in item]
    check(len(set(ids)) == len(ids), "Name each sound once.")
    if action not in ("add", "make"):
        for ident in ids:
            check(ident in rows, f"There is no sound {ident}. " + (f"This project has {', '.join(map(str, rows))}." if rows else
                                                                  "This project has none yet."))
    said = {}
    if action in ("add", "make"):
        taken = {*ids, *rows}
        check(len(taken) + len(given) - len(ids) <= sounds.MOST, f"A project has at most {sounds.MOST} sounds.")
        create = add if action == "add" else make
        said["sounds"] = [create(sdk, root, staged, rows, item, taken) for item in given]
        ids = [row["id"] for row in said["sounds"]]
    elif action == "change":
        for item in given:
            row = rows[item["id"]]
            row.update({k: item[k] for k in ("name", "volume", "kind", "near", "far") if k in item})
            reach(row)
            if "kind" in item:
                path = root / row["file"]
                size = size_of(root, staged, row["file"])
                with open(path, "rb", opener=pm.opener_nofollow) as f:
                    sounds.in_time(row["name"], row["kind"], sounds.facts(f.read(44), size)["seconds"])
    elif action == "remove":
        used = users(staged)
        for ident in ids:
            by = used.get(ident, [])
            check(not by, f"Sound {ident} ({rows[ident]['name']}) is still named by {', '.join(by[:4])}. Change that first.")
            del rows[ident]
        said["next"] = "The files stay in the project. project_revert brings the list back."
    else:
        for cue, ident in ((item["cue"], item.get("id")) for item in args["cues"]):
            check(ident in (None, 0) or ident in rows, f"There is no sound {ident} for the cue {cue}. Add it first.")
            check(not ident or rows[ident]["kind"] != "music", f"The cue {cue} needs an effect or a voice, and sound {ident} is music.")
            cues.pop(cue, None)
            if ident is not None:
                cues[cue] = ident
    if action in ("add", "make"):
        together(root, staged, rows)
    write_list(staged, [rows[n] for n in sorted(rows)], cues)
    return said


def together(root, staged, rows):
    check(len(rows) <= sounds.MOST, f"A project has at most {sounds.MOST} sounds.")
    sizes = sorted(((size_of(root, staged, row["file"]), row["id"], row["name"]) for row in rows.values()), reverse=True)
    check(sum(s[0] for s in sizes) <= sounds.PROJECT_LIMIT, f"All sounds together can take {sounds.PROJECT_LIMIT >> 20} MiB. The largest are "
          + ", ".join(f"{n} {name} ({b / 2**20:.0f} MiB)" for b, n, name in sizes[:4]) + ".")


def add(sdk, root, staged, rows, item, taken, ready=None):
    """One new sound from the imports folder, or from `ready`: the file, its plain WAV and what was done to it."""
    file, kind = item["file"], item["kind"]
    suffix = file.rpartition(".")[2]
    if ready:
        raw, data, done = ready
    else:
        check(os.path.lexists(root / "imports" / file), f"There is no file {file} in the imports folder of {root.name}.")
        raw = pm.read(pm.resource(root, "imports/" + file, "." + suffix), sounds.ORIGINAL_LIMIT)
        check(item.get("sha256", (whole := hashlib.sha256(raw).hexdigest())) == whole, f"{file} changed since its hash was taken.")
        data, done = sounds.convert(raw, file, kind)
    old = rows.get(item.get("id"), {})
    ident = item.get("id") or next((n for n in range(1, sounds.MOST + 1) if n not in taken), None)
    check(ident, f"A project has at most {sounds.MOST} sounds.")
    taken.add(ident)
    stem = re.sub(r"[^ -~]+|[_\s]+", " ", file.rpartition(".")[0]).strip()[:40].strip() or "Sound"
    row = {"id": ident, "name": item.get("name") or old.get("name") or stem, "file": put(root, staged, stem, data, "wav"), "kind": kind}
    here = next(p for p in (staged.root / row["file"], root / row["file"]) if p.exists())
    seen = measured(sdk, here, kind)
    row["volume"] = item.get("volume", old.get("volume", seen.get("volume", USUAL)))
    if done:
        row["original"] = put(root, staged, stem, raw, sounds.known(raw))
    # Studio takes a file from anywhere. Then only the file itself speaks, and no text beside it.
    words, by = pm.intake_module().origins.rights(file, {file: raw}, None if ready else root / "imports", item.get("rights"))
    if words:       # Beside the sound, because an older kit takes no other word in the list.
        path = row["file"] + RIGHTS
        if not os.path.lexists(root / path):
            (staged.root / path).parent.mkdir(exist_ok=True)
            (staged.root / path).write_bytes(json.dumps({"file": file, "sha256": hashlib.sha256(raw).hexdigest(), "rights": words, "said_by": by}, indent=1).encode())
        else:
            kept = json.loads(pm.read(pm.resource(root, path, ".json"), 64 << 10))["rights"]
            check(kept == words or not item.get("rights"), f"The project keeps other rights for this sound: {' '.join(kept.split())[:200]}. They are in {path}. Remove that file by hand first.")
            words = kept
    row.update({k: v for source in (old, item) for k, v in source.items() if k in ("near", "far")})
    reach(row)
    rows[ident] = row
    found = {**seen, **sounds.facts(data, len(data)), **({"converted": done} if done else {}), **row, **({"rights": " ".join(words.split())[:400]} if words else {})}
    return {**found, **({"advice": told} if (told := advice(kind, seen)) else {})}


def reach(row):
    """Leave the usual distances out, so that a manifest only says what somebody chose."""
    near, far = row.get("near", sounds.NEAR), row.get("far", sounds.FAR)
    check(near < far, f"{row['name']}: near ({near} m) must be below far ({far} m).")
    for key, usual in (("near", sounds.NEAR), ("far", sounds.FAR)):
        if row.get(key) == usual:
            del row[key]


def put(root, staged, name, raw, suffix):
    """Write a new file into the private copy, unless the project has the same content already."""
    path = sounds.path_for(name, raw, suffix)
    if os.path.lexists(root / path):
        check(pm.read(pm.resource(root, path, "." + suffix), sounds.ORIGINAL_LIMIT) == raw,
              f"{path} exists with other content. Its name is the hash of what it should hold, so remove that file by hand.")
    elif not os.path.lexists(staged.root / path):
        (staged.root / path).parent.mkdir(exist_ok=True)
        (staged.root / path).write_bytes(raw)
    return path


def write_list(staged, rows, cues):
    meta = staged.meta
    for key, value in (("sounds", rows), ("cues", cues)):
        doc = json.loads(meta)
        if value and doc.get(key) != value:
            meta = game_tools.set_field(meta, doc, key, value)
        elif not value and key in doc:
            meta = game_tools.drop_field(meta, key)
    check(meta != staged.meta, "No change to publish.")
    (staged.root / "parallax.json").write_bytes(meta)


def new_files(original, candidate):
    """Files that commit has to bring into the project before the list names them."""
    for row in sounds.listing(candidate.doc)[0]:
        for file in (row["file"], row.get("original"), row["file"] + RIGHTS):
            if file and not os.path.lexists(original.root / file) and os.path.lexists(candidate.root / file):
                yield file


def bring(root, staged):
    """Copy the sounds that this game can play into the private copy, for an export. The export checks them."""
    wanted = {row["id"] for row in sounds.shipped(staged.doc, staged.raws)[0]}
    for row in staged.sounds:
        for file in (row["file"], row.get("original")) if row["id"] in wanted else ():
            # An original that somebody deleted to save space is no loss.
            if file and not os.path.lexists(staged.root / file) and (file == row["file"] or os.path.lexists(root / file)):
                size_of(root, staged, file) if file == row["file"] else pm.regular(root / file, sounds.ORIGINAL_LIMIT)
                (staged.root / file).parent.mkdir(exist_ok=True)
                pm.write_new(staged.root / file, pm.resource(root, file, Path(file).suffix))


def mistakes(sdk, root, project, rows):
    """What a player would hear as wrong, measured in the files that this game uses."""
    names, found, loud = {n for raw in project.raws for n, _, _ in sounds.named(raw)}, [], {}
    names |= set(sounds.listing(project.doc)[1].values())

    def warn(row, code, message, **more):
        found.append({**more, "code": code, "sound": row["id"], "message": f"Sound {row['id']} {row['name']} {message}"})
    for row in rows:
        seen = measured(sdk, root / row["file"], row["kind"]) if row["id"] in names else {}
        if not seen:
            continue
        if seen["loudness_db"] is None:
            warn(row, "sound_silent", "is a silent file. Import another one.")
            continue
        if seen["clipped"] > seen["seconds"] * 20:
            warn(row, "sound_clipped", f"has {seen['clipped']} samples at full scale and may be distorted. A lower volume does not help. Import a quieter original.")
        if row["kind"] == "music" and seen["channels"] == 1:
            warn(row, "music_mono", "is music in mono. It has no width. Import a stereo version if there is one.")
        if not row["volume"]:
            continue
        over = 20 * math.log10(row["volume"] / seen["volume"])
        if over >= 6:
            warn(row, "sound_loud", f"is {over:.0f} dB above the usual level of {row['kind']}. Volume {seen['volume']} suits the other sounds.")
        loud[row["id"]] = seen["loudness_db"] + 20 * math.log10(row["volume"] / 100)
    kinds, several = {row["id"]: row for row in rows}, len(project.levels) > 1
    for level, (raw, (_, _, scene)) in enumerate(zip(project.raws, project.levels), 1):
        used = {n for n, _, action in sounds.named(raw) if action != "stop" and n in loud}
        voices = [n for n in used if kinds[n]["kind"] == "voice"]
        music = [n for n in used if kinds[n]["kind"] == "music"]
        if not voices or not music:
            continue
        # The room says how much of the music is left while somebody speaks.
        left = (scene.game.systems.get("room") or [{}])[0].get("duck", 35)
        low, high = min(voices, key=loud.get), max(music, key=loud.get)
        gap = loud[low] - loud[high] - 20 * math.log10(left / 100) if left else math.inf
        if gap < 3:
            warn(kinds[low], "voice_covered", f"is hard to understand under music {high} {kinds[high]['name']}: only {gap:.0f} dB above it. "
                 "Lower the music, or duck in the room. project_replay with audio reports voice_covered.", **({"level": level} if several else {}))
    return found


def findings(root, project, sdk=None):
    """What project_check says about sounds: damaged files are issues, and numbers without a sound are silent."""
    issues, warnings, kinds, several = [], [], {}, len(project.levels) > 1
    rows, cues = sounds.listing(project.doc)
    for row in rows:
        kinds[row["id"]] = row["kind"]
        try:
            size_of(root, project, row["file"])
            sounds.verify(row, pm.read(pm.resource(root, row["file"], ".wav"), sounds.FILE_LIMIT))
        except (OSError, ValueError) as error:
            issues.append({"code": "sound_file", "message": f"{row['file']} cannot be read." if isinstance(error, OSError) else str(error)})

    def look(ident, what, action, level):
        kind, extra = kinds.get(ident), {"level": level} if several and level else {}
        if kind is None:
            warnings.append({**extra, "code": "no_sound", "message": f"{what} names sound {ident}, which is not in the list. It stays silent."})
        elif (kind == "music") != (action == "music") or action == "loop" and kind != "effect":
            want = {"music": "music", "loop": "an effect"}.get(action, "an effect or a voice")
            warnings.append({**extra, "code": "sound_kind", "message": f"{what} needs {want}, and sound {ident} is {kind}."})
    for cue, ident in cues.items():
        if ident:
            look(ident, f"The cue {cue}", "play", None)
    for level, raw in enumerate(project.raws, 1):
        for ident, what, action in sounds.named(raw):
            if action != "stop":
                look(ident, what[0].upper() + what[1:], action, level)
    if sdk and not issues:
        warnings += mistakes(sdk, root, project, rows)
    return {"issues": issues, "warnings": warnings}


def bring_in(sdk, root, path, kind=None, name=None, ident=None):
    """What the command does. The slow part, the conversion, happens before anybody has to wait for the project."""
    root = Path(os.path.abspath(root))
    check(kind or ident, "Choose effect, voice or music.")
    check(name is None or re.fullmatch(r"[ -~]{1,40}", name) and name.strip(), "Give a name of 1 to 40 plain letters, digits and signs.")
    with pm.lock(root):
        rows = {row["id"]: row for row in pm.Project(root).sounds}
    check(ident is None or ident in rows, f"There is no sound {ident} in this project.")
    kind = kind or rows[ident]["kind"]
    file = path.name if path.name.isascii() else "sound" + path.suffix
    check(path.is_file(), f"{file} is not there any more, or it is not a file.")
    check(re.fullmatch(r"\.(wav|mp3|ogg|flac|aiff?|m4a)", path.suffix, re.I), "Choose a WAV, MP3, OGG, FLAC, AIFF or M4A file.")
    with open(path, "rb") as f:
        raw = f.read(sounds.ORIGINAL_LIMIT + 1)
    check(len(raw) <= sounds.ORIGINAL_LIMIT, f"{file} is larger than {sounds.ORIGINAL_LIMIT >> 20} MiB.")
    ready = raw, *sounds.convert(raw, file, kind)
    with pm.lock(root, True), tempfile.TemporaryDirectory() as tmp:
        original = pm.Project(root)
        game_tools.game_only(original)
        original.stage(stage := Path(tmp) / "project")
        staged = pm.Project(stage)
        listed, cues = sounds.listing(staged.doc)
        rows = {row["id"]: dict(row) for row in listed}
        check(ident is None or ident in rows, f"There is no sound {ident} in this project any more.")
        item = {"file": file, "kind": kind, **({"name": name} if name else {}), **({"id": ident} if ident else {})}
        found = add(sdk, root, staged, rows, item, set(rows), ready)
        together(root, staged, rows)
        write_list(staged, [rows[n] for n in sorted(rows)], cues)
        pm.commit(original, pm.Project(stage), False)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", type=Path)
    parser.add_argument("file", type=Path)
    parser.add_argument("--kind", choices=list(sounds.SECONDS))
    parser.add_argument("--name")
    parser.add_argument("--id", type=int)
    args = parser.parse_args()
    try:
        found = bring_in(Path(__file__).resolve().parents[1], args.project, args.file, args.kind, args.name, args.id)
        said = {"ok": True, "message": f"{found['name']} is sound {found['id']}: {found['kind']}, {found['seconds']:.1f} s, volume {found['volume']}.",
                **{k: found[k] for k in ("id", "file", "kind", "volume", "seconds", "advice") if k in found}}
    except (OSError, ValueError, KeyError, RecursionError) as error:
        # A sentence of these tools is for people. Everything else is not.
        known = isinstance(error, ValueError) and not isinstance(error, (UnicodeError, json.JSONDecodeError))
        said = {"ok": False, "message": str(error) if known else "The sound could not be saved. Look at the space on the disk and the rights of the project folder."}
    said["message"] = said["message"].encode("ascii", "replace").decode()[:199]
    print(json.dumps(said))
    return 0 if said["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
