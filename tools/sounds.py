"""Sound files of a project: the list in parallax.json, and imports turned into the one form that both players read.

The format is section 15 of PLAY.md."""
import array
import contextlib
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile

RATES = (8000, 11025, 16000, 22050, 24000, 32000, 44100, 48000)
SECONDS = {"effect": 30, "voice": 120, "music": 600}
MOST = 64
FILE_LIMIT = 44 + SECONDS["music"] * 48000 * 4
PROJECT_LIMIT = 256 << 20
ORIGINAL_LIMIT = 256 << 20
CUES = ("dash", "collect", "hit", "defeat", "press", "win", "lose", "shoot", "jump", "land", "open", "checkpoint",
        "key", "power", "spawn", "push", "respawn", "thunder", "buy")
EFFECTS = ("wood", "metal", "coin", "glass", "splash", "step", "switch", "thud")
ACTIONS = {30: "play", 31: "loop", 32: "stop", 33: "music"}
FIELDS = {"id", "name", "file", "kind", "volume"}
NEAR, FAR = 4, 40  # metres: full volume up to the first, silence from the second
IMPORT = r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,119}\.(?:wav|mp3|ogg|flac|aiff?|m4a|WAV|MP3|OGG|FLAC|AIFF?|M4A)"
ENDINGS = ("wav", "mp3", "ogg", "flac", "aiff", "m4a")     # of an original that is kept
PATH = r"sounds/[a-z0-9_]{1,40}_([0-9a-f]{16})"
HEADER = "<4sI4s4sIHHIIHH4sI"
LISTEN_MS = 3000


def check(ok, message):
    if not ok:
        raise ValueError(message)


def whole(value, low, high):
    return type(value) is int and low <= value <= high


def listing(doc):
    """The sounds and cues of a manifest. A project without any gives [] and {}."""
    rows, cues = doc.get("sounds", []), doc.get("cues", {})
    if "sounds" in doc:
        check(isinstance(rows, list) and 1 <= len(rows) <= MOST, f"sounds needs 1 to {MOST} entries, or leave the key out.")
    before, kinds = 0, {}
    for n, row in enumerate(rows, 1):
        check(isinstance(row, dict) and FIELDS <= set(row) <= FIELDS | {"original", "near", "far"},
              f"Sound {n} needs exactly id, name, file, kind and volume, and may have original, near and far.")
        check(whole(row["id"], 1, MOST), f"Sound {n}: id must be 1 to {MOST}.")
        check(row["id"] > before, f"Sound {n}: list the sounds by ascending id, each id once.")
        before = row["id"]
        called = f"Sound {before}"
        check(isinstance(row["name"], str) and re.fullmatch(r"[ -~]{1,40}", row["name"]),
              f"{called}: name must have 1 to 40 plain ASCII characters.")
        check(isinstance(row["kind"], str) and row["kind"] in SECONDS, f"{called}: kind must be {', '.join(SECONDS)}.")
        check(whole(row["volume"], 0, 100), f"{called}: volume must be 0 to 100 percent.")
        check(isinstance(row["file"], str) and re.fullmatch(PATH + r"\.wav", row["file"]),
              f"{called}: file must be sounds/<name>_<16 hex digits>.wav, as project_sound writes it.")
        check("original" not in row or isinstance(row["original"], str) and re.fullmatch(PATH + rf"\.({'|'.join(ENDINGS)})", row["original"]),
              f"{called}: original must be a file in sounds, as project_sound writes it.")
        check(whole(row.get("near", NEAR), 0, 399) and whole(row.get("far", FAR), 1, 400) and row.get("near", NEAR) < row.get("far", FAR),
              f"{called}: near and far are whole metres up to 400, and near ({NEAR} if absent) is below far ({FAR}).")
        kinds[before] = row["kind"]
    check(isinstance(cues, dict) and set(cues) <= set(CUES), f"cues takes only {', '.join(CUES)}.")
    for cue, ident in cues.items():
        check(whole(ident, 0, MOST), f"Cue {cue} needs the id of a sound, or 0 for silence.")
    return rows, cues


def header(rate, channels, size):
    return struct.pack(HEADER, b"RIFF", 36 + size, b"WAVE", b"fmt ", 16, 1, channels, rate, rate * channels * 2,
                       channels * 2, 16, b"data", size)


def facts(head, size):
    """Rate, channels and seconds of a file in the one form. `head` holds at least its first 44 bytes."""
    check(size > 44 and len(head) >= 44, "This is not a WAV file of a project.")
    channels, rate = struct.unpack_from("<HI", head, 22)
    check(channels in (1, 2) and rate in RATES and (size - 44) % (2 * channels) == 0
          and head[:44] == header(rate, channels, size - 44),
          "This is not a WAV file of a project: it needs a 44 byte header and 16 bit PCM in one or two channels.")
    return {"rate": rate, "channels": channels, "seconds": (size - 44) / (2 * channels * rate)}


def matches(row, digest):
    return digest[:16] == re.fullmatch(PATH + r"\.wav", row["file"])[1]


def verify(row, raw, size=None, digest=None):
    """The facts of one listed file, after its hash, form and length. `raw` can be the start of a file already hashed."""
    called = f"Sound {row['id']} ({row['name']})"
    check(matches(row, digest or hashlib.sha256(raw).hexdigest()),
          f"{called}: the content of {row['file']} changed. Import it again with project_sound.")
    try:
        found = facts(raw, len(raw) if size is None else size)
    except ValueError as error:
        raise ValueError(f"{called}: {error}") from None
    in_time(called, row["kind"], found["seconds"])
    return found


def excerpt(row, file, size, start_ms, duration_ms):
    """Authenticate the whole import in one pass. Keep only the requested interleaved frames."""
    check(whole(start_ms, 0, 599999) and whole(duration_ms, 1, LISTEN_MS), "Invalid audition interval.")
    head = file.read(44)
    form = facts(head, size)
    in_time("The file", row["kind"], form["seconds"])
    rate, channels = form["rate"], form["channels"]
    width = 2 * channels
    total = (size - 44) // width
    # Round both boundaries down. Adjacent excerpts share no sample, even at 11025 Hz.
    start = start_ms * rate // 1000
    end = min(total, (start_ms + duration_ms) * rate // 1000)
    check(start < total, f"start_ms is past the end. The last frame starts at {(total - 1) * 1000 / rate:.3f} ms.")
    digest = hashlib.sha256(head)
    at, data = 0, bytearray()
    while at < size - 44:
        piece = file.read(min(65536, size - 44 - at))
        check(piece, "The file changed while reading it. Try again.")
        digest.update(piece)
        left, right = max(at, start * width), min(at + len(piece), end * width)
        if left < right:
            data.extend(piece[left - at:right - at])
        at += len(piece)
    check(matches(row, digest.hexdigest()), "The file changed. Import it again with project_sound.")
    info = {"source_sha256": digest.hexdigest(), "source_frames": total, "start_frame": start, "frames": end - start,
            "start_ms": round(start * 1000 / rate, 3), "duration_ms": round((end - start) * 1000 / rate, 3),
            "rate": rate, "channels": channels}
    return info, header(rate, channels, len(data)) + data


def audition(program, row, mode, clip):
    """Only the bounded, verified WAV crosses the pipe to the SDK's Blood sample reader."""
    why = "Cannot audition this sound. Rebuild bin/sound from this SDK."
    try:
        level = "source" if mode == "source" else str(row["volume"])
        run = subprocess.run([program, "--listen", level], input=clip, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=10)
        line, _, wav = run.stdout.partition(b"\n")
        check(not run.returncode and len(line) <= 4096 and len(wav) == len(clip) and wav[:44] == clip[:44], why)
        measure = json.loads(line)
        seen = {k: measure[k] for k in ("peak_db", "loudness_db", "silence_start_ms", "silence_end_ms", "clipped")}
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, KeyError):
        raise ValueError(why) from None
    return {**seen, "silent": seen["peak_db"] is None, "bytes": len(wav), "sha256": hashlib.sha256(wav).hexdigest()}, wav


class TooLong(ValueError):
    pass


def in_time(called, kind, seconds):
    most = SECONDS[kind]
    longer = next((k for k, s in SECONDS.items() if s >= seconds), None)
    if seconds > most:
        raise TooLong(f"{called} has {seconds:.1f} s, and {kind} has at most {most} s."
                      + (f" Cut it, or import it as {longer}." if longer else " Cut it."))


def known(raw):
    """What the content is, whatever the name says."""
    if raw[:4] in (b"RIFF", b"RF64") and raw[8:12] == b"WAVE":
        return "wav"
    if raw[:4] == b"OggS":
        return "ogg"
    if raw[:4] == b"fLaC":
        return "flac"
    if raw[:4] == b"FORM" and raw[8:12] in (b"AIFF", b"AIFC"):
        return "aiff"
    if raw[4:8] == b"ftyp" and raw[8:12] in (b"M4A ", b"mp42", b"mp41", b"isom", b"iso2", b"dash"):
        return "m4a"
    if raw[:3] == b"ID3" or len(raw) > 1 and raw[0] == 0xff and raw[1] & 0xe6 == 0xe2:  # Layer III
        return "mp3"
    return None


def samples(raw):
    """(rate, channels, 16 bit PCM, bits before) of a WAV file, or None for one that only a converter reads."""
    at, form, data = 12, None, None
    while at + 8 <= len(raw) and data is None:
        name, size = struct.unpack_from("<4sI", raw, at)
        if name == b"fmt " and size >= 16 and at + 24 <= len(raw):
            form = struct.unpack_from("<HHIIHH", raw, at + 8)
            if form[0] == 0xfffe and size >= 40 and at + 48 <= len(raw):
                form = (struct.unpack_from("<H", raw, at + 32)[0], *form[1:])
        elif name == b"data":
            # A program that writes to a pipe does not know the size and leaves 0 or the highest number.
            data = raw[at + 8:] if size in (0, 0xffffffff) else raw[at + 8:at + 8 + size]
        at += 8 + size + (size & 1)
    if not form or data is None:
        return None
    code, channels, rate, _, _, bits = form
    if channels not in (1, 2) or rate not in RATES or (code, bits) not in ((1, 8), (1, 16), (1, 24), (1, 32), (3, 32)):
        return None
    width = bits // 8
    data = data[:len(data) - len(data) % (width * channels)]
    if width != 2:
        out = bytearray(len(data) // width * 2)
        if code == 3:
            floats = array.array("f", data)
            for i in range(0, len(floats), 1 << 20):
                part = array.array("h", [int(max(-1.0, min(1.0, v)) * 32767) if v == v else 0 for v in floats[i:i + (1 << 20)]])
                out[2 * i:2 * i + 2 * len(part)] = part.tobytes()
        elif width == 1:
            out[1::2] = data.translate(bytes(v ^ 0x80 for v in range(256)))
        else:
            out[0::2], out[1::2] = data[width - 2::width], data[width - 1::width]
        data = bytes(out)
    return rate, channels, data, bits


def by_ffmpeg(tool, raw, form, seconds, *more):
    """The file as WAV. ffmpeg sees only the bytes, opens nothing and writes no more than `seconds`."""
    cut = silence(without_tags(raw) or b"") if form == "mp3" else None
    if cut:         # From a pipe ffmpeg leaves the silence at the end, and below 32000 Hz some at the start.
        more = ("-af", f"atrim=start_sample={cut[0]}" + (f":end_sample={cut[1]}" if cut[1] else "") + ",asetpts=PTS-STARTPTS", *more)
    with tempfile.TemporaryDirectory(prefix="px-sound-") if form == "m4a" else contextlib.nullcontext() as folder:
        source = "pipe:0"
        if folder:      # Its table of contents is often at the end, so ffmpeg has to jump about in it.
            source = os.path.join(folder, "sound.m4a")
            with open(source, "xb") as f:
                f.write(raw)
        run = subprocess.run([tool, "-nostdin", "-hide_banner", "-v", "error", "-protocol_whitelist", "pipe,file" if folder else "pipe", "-f", "mov" if folder else form,
                              *(["-enable_drefs", "0", "-use_absolute_path", "0"] if folder else []), *(["-flags2", "+skip_manual"] if cut else []), "-i", source,
                              "-map", "0:a:0", "-t", str(seconds), *more, "-c:a", "pcm_s16le", "-bitexact", "-f", "wav", "pipe:1"],
                             input=b"" if folder else raw, capture_output=True, timeout=300)
    if run.returncode or not run.stdout:
        said = re.sub(r"[^ -~]+", " ", run.stderr.decode("utf-8", "replace")).strip()
        said = re.sub(r"\[[^\]]* @ 0x[0-9a-f]+\] ?|Error opening input files?:? ?|file pipe:0\. ?", "", said).strip()
        if re.fullmatch(r"(?:(?:End of file|Invalid data found when processing input|moov atom not found) ?)*", said):
            raise ValueError(f"This {form.upper()} file is cut off or damaged. Export or download it again.")
        raise ValueError(f"ffmpeg could not read this {form.upper()} file: {said[:200]}")
    return run.stdout


def convert(raw, file, kind):
    """(the file in the one form, what was done to its samples or None)"""
    form, want = known(raw), {"aif": "aiff"}.get(end := file.rpartition(".")[2].lower(), end)
    if form != want:
        raise ValueError(f"{file} is not {'a' if want == 'wav' else 'an'} {want.upper()} file" + (
            f", its content is {form.upper()}. Rename it." if form else
            ". It holds text, perhaps the error message of the service that should have made it." if raw[:1] in (b"{", b"<", b"[") else "."))
    found = samples(raw) if form == "wav" else None
    if found:
        done = f"{found[3]} bit to 16 bit" if found[3] != 16 else None
    else:
        tool = shutil.which("ffmpeg")
        check(tool, f"{file} needs a conversion to 16 bit WAV, and ffmpeg is not installed. Install ffmpeg, or export the sound as "
                    "WAV with at most 48000 Hz, mono or stereo.")
        try:
            # One second more than allowed is enough to notice that a file is too long.
            limit = SECONDS[kind] + 1
            out = by_ffmpeg(tool, raw, form, limit)
            if form == "flac" and len(raw) > 26 and (whole := int.from_bytes(raw[18:26], "big") & (1 << 36) - 1):
                rate, channels = struct.unpack_from("<I", out, 24)[0], struct.unpack_from("<H", out, 22)[0]
                check((len(out) - 44) // (2 * channels) >= min(whole, limit * rate) - 1, f"{file} is cut off. Export or download it again.")
            channels, rate = struct.unpack_from("<HI", out, 22)
            if channels > 2 or rate not in RATES:
                rate = next((r for r in RATES if r >= rate), RATES[-1])
                out = by_ffmpeg(tool, raw, form, limit, "-ar", str(rate), "-ac", str(min(channels, 2)))
            found = samples(out)
        except (OSError, subprocess.TimeoutExpired):
            raise ValueError(f"ffmpeg did not finish with {file}.") from None
        check(found, f"ffmpeg gave no usable WAV for {file}.")
        done = f"{form.upper()} to 16 bit WAV with ffmpeg, {found[0]} Hz"
        if form == "mp3" and not silence(without_tags(raw) or b""):
            done += ". This MP3 does not say how much silence its encoder added, so it can start up to 0.05 s late and leave a gap in a loop. OGG and WAV keep their time"
    rate, channels, pcm, _ = found
    check(pcm, f"{file} contains no sound.")
    in_time(file, kind, len(pcm) / (2 * channels * rate))
    return header(rate, channels, len(pcm)) + pcm, done


def without_tags(raw):
    """An MP3 file without what its maker wrote about it. The frame with "Xing" or "Info" stays, because it tells a decoder
    how much silence to cut. None when no sound follows."""
    while raw[:3] == b"ID3" and len(raw) > 10:
        size = raw[6] << 21 | raw[7] << 14 | raw[8] << 7 | raw[9]
        raw = raw[10 + size + (10 if raw[5] & 16 else 0):]
    while True:
        if raw[-128:-125] == b"TAG":
            raw = raw[:-128]
        elif raw[-32:-24] == b"APETAGEX":
            size, _, flags = struct.unpack_from("<III", raw, len(raw) - 20)
            raw = raw[:-min(len(raw), size + (32 if flags >> 31 else 0))]
        else:
            return raw if known(raw) == "mp3" and raw[:3] != b"ID3" else None


def words_of(raw):
    """What a sound file says about its title, its maker and its rights, as one line. A damaged one says nothing."""
    found, form = {}, known(raw)

    def tell(key, text):
        text = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", text).split())[:400].rstrip(".")
        if text and key:
            found.setdefault(key, text)

    def comments(at):       # Of Vorbis, Opus and FLAC.
        at += 4 + int.from_bytes(raw[at:at + 4], "little")
        for _ in range(min(int.from_bytes(raw[at:at + 4], "little"), 200)):
            size = int.from_bytes(raw[at + 4:at + 8], "little")
            key, _, text = raw[at + 8:at + 8 + min(size, 2000)].decode("utf-8", "replace").partition("=")
            tell({"title": "title", "artist": "by", "copyright": "rights", "license": "licence", "licence": "licence"}.get(key.lower()), text)
            at += 4 + size
    if raw[:3] == b"ID3" and len(raw) > 10:
        size = lambda b, bits: sum(v << bits * (3 - i) for i, v in enumerate(b))    # noqa: E731
        at, end, newest = 10, min(10 + size(raw[6:10], 7), len(raw)), raw[3] == 4
        while raw[3] in (3, 4) and at + 10 < end and raw[at:at + 4].isalnum():
            name, long = raw[at:at + 4], size(raw[at + 4:at + 8], 7 if newest else 8)
            body = raw[at + 10:at + 10 + min(long, 4000)]
            at += 10 + long
            if name[:1] == b"T" and body:
                text = body[1:].decode({1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(body[0], "latin-1"), "replace")
                key = {b"TIT2": "title", b"TPE1": "by", b"TCOP": "rights"}.get(name)
                if name == b"TXXX":
                    own, _, text = text.partition("\0")
                    key = "licence" if own.lower().strip("\ufeff") in ("license", "licence") else None
                tell(key, text.strip("\ufeff\0"))
            elif name == b"WCOP":
                tell("licence", body.decode("latin-1"))
    elif form == "ogg":
        for mark in (b"\x03vorbis", b"OpusTags"):
            if 0 < (at := raw.find(mark, 0, 4096)):
                comments(at + len(mark))
                break
    elif form == "flac":
        at = 4
        while at + 4 < len(raw):
            size = int.from_bytes(raw[at + 1:at + 4], "big")
            if raw[at] & 127 == 4:
                comments(at + 4)
            if raw[at] & 128:
                break
            at += 4 + size
    elif form == "wav" and 0 < (at := raw.find(b"INFO")) and raw[at - 8:at - 4] == b"LIST":
        end = min(at - 4 + int.from_bytes(raw[at - 4:at], "little"), len(raw))
        at += 4
        while at + 8 < end:
            size = int.from_bytes(raw[at + 4:at + 8], "little")
            tell({b"INAM": "title", b"IART": "by", b"ICOP": "rights"}.get(raw[at:at + 4]), raw[at + 8:at + 8 + min(size, 2000)].decode("utf-8", "replace"))
            at += 8 + size + (size & 1)
    told = [found.get("title"), "By " + found["by"] if "by" in found else None, found.get("rights"), found.get("licence")]
    return ". ".join(t for t in told if t) if found.keys() - {"title"} else ""


def silence(raw):
    """What the first frame of an MP3 without tags says about the silence that its encoder added: (the first sample of the sound,
    the one after its last or 0 if the file does not say it), or None. Without that a loop has a gap."""
    if len(raw) < 200 or known(raw) != "mp3":
        return None
    newest, mono = raw[1] >> 3 & 3 == 3, raw[3] >> 6 == 3
    at = 4 + (2 if not raw[1] & 1 else 0) + ((17 if mono else 32) if newest else (9 if mono else 17))
    if raw[at:at + 4] not in (b"Xing", b"Info"):
        return None
    flags = int.from_bytes(raw[at + 4:at + 8], "big")
    frames = int.from_bytes(raw[at + 8:at + 12], "big") if flags & 1 else 0
    at += 8 + 4 * (flags & 1) + 4 * (flags >> 1 & 1) + 100 * (flags >> 2 & 1) + 4 * (flags >> 3 & 1)
    # 9 bytes name the encoder, and the delay is 12 bits at 21.
    both = int.from_bytes(raw[at + 21:at + 24], "big")
    if not raw[at:at + 1].isalpha() or not both >> 12:
        return None
    # A decoder adds 529 samples of its own at the start.
    begin, end = (both >> 12) + 529, frames * (1152 if newest else 576) - (both & 4095) + 529
    return begin, end if end > begin else 0


def gapless(raw):
    return silence(raw) is not None


def references(raw):
    """(sound, index, action) for each scene reference. The index is that of a rule, for "say" that of an acting row, and None for the soundtrack."""
    lines = raw.decode("ascii").splitlines()
    if not lines or lines[0] != "PARALLAX 6":
        return
    placements, components, rules, *_ = map(int, lines[2].split())
    if music := int(lines[3].split()[42]):
        yield music, None, "music"
    for i, line in enumerate(lines[4 + placements + components:][:rules]):
        row = [int(n) for n in line.split()]
        action = ACTIONS.get(row[3])
        if action and row[5] > 0:
            yield row[5], i, action
    # What somebody says. The section stands behind everything that is counted in line 2, so no text is taken for it.
    for at in range(4 + sum(map(int, lines[2].split()[:5])), len(lines)):
        if head := re.fullmatch("@acting ([1-9][0-9]{0,3})", lines[at]):
            for i, line in enumerate(lines[at + 1:][:int(head[1])]):
                row = line.split()
                if len(row) > 9 and row[3] == "3" and int(row[9]) > 0:
                    yield int(row[9]), i, "say"


def named(raw):
    """(sound, what names it, action) for every sound used by a scene."""
    for ident, index, action in references(raw):
        yield ident, "the setting soundtrack" if index is None else f"{'acting' if action == 'say' else 'rule'} {index}", action


def shipped(doc, scenes):
    """The sounds and cues of a manifest that a game with these scenes can play, without the originals."""
    rows, cues = listing(doc)
    wanted = {n for raw in scenes for n, _, action in named(raw) if action != "stop"} | set(cues.values())
    rows = [{k: v for k, v in row.items() if k != "original"} for row in rows if row["id"] in wanted]
    have = {0, *(row["id"] for row in rows)}
    return rows, {cue: n for cue, n in cues.items() if n in have}


def path_for(name, raw, suffix):
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40].strip("_") or "sound"
    return f"sounds/{slug}_{hashlib.sha256(raw).hexdigest()[:16]}.{suffix}"
