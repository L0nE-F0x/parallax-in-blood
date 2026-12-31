"""Pictures of other programs as PNG or JPEG, and the maps of a material found by their names.

bin/picture decodes PNG, JPEG, TGA, BMP, PSD, GIF, HDR, EXR, DDS and KTX2. WebP comes from the libwebp of the system,
AVIF and the rest from ffmpeg, if there is one. Everything here runs in the offline worker of tools/intake.py.
"""
import ctypes
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import zlib

if __package__:
    from .intake_bc7 import flat as by_bc7, is_bc7
else:
    from intake_bc7 import flat as by_bc7, is_bc7

SIDE = 4096            # the widest picture that both players and the browser take without trouble
BYTES = 30 << 20       # of one packed picture. The readers take 32 MiB.
PHOTO = 4 << 20       # A larger PNG without transparency becomes a JPEG of quality 95 with full colour.
SUFFIXES = ("png", "jpg", "jpeg", "webp", "tga", "bmp", "psd", "gif", "hdr", "exr", "dds", "ktx2", "avif", "ppm", "tif", "tiff", "jfif", "ase", "aseprite", "svg")
PIXELS = 1 << 26


def check(ok, message):
    if not ok:
        raise ValueError(message)


def known(data):
    """What the content is, whatever the name says. None for no picture."""
    head = bytes(data[:32])
    for start, kind in ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"), (b"8BPS", "psd"), (b"GIF8", "gif"), (b"DDS ", "dds"),
                        (b"\xabKTX 20\xbb", "ktx2"), (b"\xabKTX 11\xbb", "ktx"), (b"v/1\x01", "exr"), (b"#?RADIANCE", "hdr"), (b"#?RGBE", "hdr"), (b"II*\0", "tif"),
                        (b"MM\0*", "tif"), (b"P6", "ppm"), (b"P5", "ppm")):
        if head.startswith(start):
            return kind
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[4:12] in (b"ftypavif", b"ftypavis"):
        return "avif"
    if head[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1"):
        return "heic"
    if head[4:6] == b"\xe0\xa5" and len(data) >= 32 and head[12:14] in (b"\x08\0", b"\x10\0", b"\x20\0"):
        return "ase"
    if head[:2] == b"BM" and len(data) > 54 and struct.unpack_from("<I", head, 14)[0] in (12, 40, 52, 56, 108, 124):
        return "bmp"
    if len(data) > 18 and head[1] < 2 and head[2] in (1, 2, 3, 9, 10, 11) and head[16] in (8, 15, 16, 24, 32) and head[12:14] != b"\0\0" and head[14:16] != b"\0\0":
        return "tga"
    if head.removeprefix(b"\xef\xbb\xbf").lstrip()[:1] == b"<":
        if __package__:
            from .intake_svg import is_svg
        else:
            from intake_svg import is_svg
        return "svg" if is_svg(data) else None
    return None


def mime(data):
    return "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"


def png(wide, high, lanes, rows, level=6):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    kind = {1: 0, 3: 2, 4: 6}[lanes]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wide, high, 8, kind, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, level)) + chunk(b"IEND", b""))


def unfiltered(kind, row, above, step):
    """One row of a PNG without its filter."""
    if kind == 0:
        return bytes(row)
    if kind == 2:
        return bytes((a + b) & 255 for a, b in zip(row, above))
    out = bytearray(step) + row
    up = bytes(step) + above
    for k in range(step, len(out)):
        left, over = out[k - step], up[k]
        if kind == 1:
            guess = left
        elif kind == 3:
            guess = (left + over) // 2
        else:
            corner = up[k - step]
            a, b, c = abs(over - corner), abs(left - corner), abs(left + over - 2 * corner)
            guess = left if a <= b and a <= c else over if b <= c else corner
        out[k] = (out[k] + guess) & 255
    return bytes(out[step:])


def by_webp(data):
    """Width, height and RGBA bytes from the library that browsers and desktops bring."""
    for name in ("libwebp.so.7", "libwebp.so.6", "libwebpdecoder.so.3", "libwebp.7.dylib", "libwebp.dll"):
        try:
            lib = ctypes.CDLL(name)
            break
        except OSError:
            continue
    else:
        return None
    lib.WebPGetInfo.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
    wide, high = ctypes.c_int(), ctypes.c_int()
    check(lib.WebPGetInfo(data, len(data), wide, high) and 0 < wide.value * high.value <= PIXELS, "This WebP picture is damaged or too large.")
    out = ctypes.create_string_buffer(wide.value * high.value * 4)
    into = lib.WebPDecodeRGBAInto
    into.argtypes, into.restype = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int], ctypes.c_void_p
    check(into(data, len(data), out, len(out), wide.value * 4), "This WebP picture is damaged. Export or download it again.")
    return wide.value, high.value, out.raw


def by_ffmpeg(path, kind):
    tool = shutil.which("ffmpeg")
    if not tool:
        return None
    raw = path.with_suffix(".rgba")
    try:
        # One frame as an uncompressed file with its size in the head.
        run = subprocess.run([tool, "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-threads", "2", "-i", path, "-frames:v", "1", "-pix_fmt", "bgra",
                              "-c:v", "bmp", "-f", "image2pipe", "-y", raw], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
        check(not run.returncode and raw.is_file() and raw.stat().st_size > 54, f"This {kind.upper()} picture is damaged or of a kind that ffmpeg cannot read.")
        data = raw.read_bytes()
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        raw.unlink(missing_ok=True)
    at, wide, high = struct.unpack_from("<I4xii", data, 10)
    down, high = high > 0, abs(high)
    check(0 < wide * high <= PIXELS and len(data) >= at + wide * high * 4, f"This {kind.upper()} picture is too large.")
    line = wide * 4
    out = bytearray(b"".join(data[at + y * line:at + (y + 1) * line] for y in (range(high - 1, -1, -1) if down else range(high))))
    out[0::4], out[2::4] = out[2::4], out[0::4]
    return wide, high, bytes(out)


class Shop:
    """Holds the pictures of one import as files in a private folder."""

    def __init__(self, folder, tool):
        self.folder, self.tool, self.count, self.seen, self.notes, self.lost = Path(folder), Path(tool), 0, {}, [], []

    def run(self, *args):
        if not self.tool.is_file():
            raise ValueError("Reading pictures of other programs needs bin/picture. Build it with make bin/picture.")
        run = subprocess.run([self.tool, *map(str, args)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=90)
        try:
            said = json.loads(run.stdout)
        except ValueError:
            raise ValueError("The picture needs more memory or time than an import may use. Save it smaller.") from None
        check(said.pop("ok"), said.get("reason", "The picture cannot be read."))
        return said

    def put(self, data, name="The picture"):
        """The picture as a file that bin/picture reads, with its facts. The same bytes come back at once."""
        key = hash(bytes(data[:4096])), len(data), zlib.crc32(data)
        if key in self.seen:
            return self.seen[key]
        kind = known(data)
        check(kind, f"{name} holds no picture that Parallax knows. Save it as PNG or JPEG."
              + (" It is a Git LFS pointer, not the picture. Download the real file." if bytes(data[:20]).startswith(b"version https://git") else ""))
        self.count += 1
        path = self.folder / f"p{self.count}.{kind}"
        path.write_bytes(data)
        try:
            if kind in ("ase", "svg"):
                if kind == "ase":
                    if __package__:
                        from .intake_sprite import flat
                    else:
                        from intake_sprite import flat
                    wide, high, pixels = flat(data)
                else:
                    if __package__:
                        from .intake_svg import flat
                    else:
                        from intake_svg import flat
                    wide, high, pixels, lost = flat(data)
                    self.lost += [f"{name}: {row[0].lower()}{row[1:]}" for row in lost]
                path = path.with_suffix(".plain")
                path.write_bytes(struct.pack("<4sIII", b"PXI1", wide, high, 0) + pixels)
            elif kind == "dds" and is_bc7(data):
                wide, high, pixels, smaller = by_bc7(data)
                if smaller:
                    self.note(f"{name}: {smaller}")
                path = path.with_suffix(".plain")
                path.write_bytes(struct.pack("<4sIII", b"PXI1", wide, high, 0) + pixels)
            elif kind in ("webp", "avif", "heic", "tif", "ktx"):
                plain = (by_webp(bytes(data)) if kind == "webp" else None) or by_ffmpeg(path, kind)
                check(plain, f"{kind.upper()} pictures need {'libwebp or ' if kind == 'webp' else ''}ffmpeg on this computer. Install it, or save the picture as PNG or JPEG.")
                wide, high, pixels = plain
                path = path.with_suffix(".plain")
                path.write_bytes(struct.pack("<4sIII", b"PXI1", wide, high, 0) + pixels)
            facts = {**self.run("facts", path), "kind": kind}
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from None
        self.seen[key] = path, facts
        return path, facts

    def ready(self, data, name="The picture", colour=True, alpha=True):
        """(bytes, MIME type, facts) of a picture that both players read. PNG and JPEG that fit stay as they are."""
        path, facts = self.put(data, name)
        clear = alpha and facts["alpha"] and facts["mean"][3] > .02
        if facts["kind"] in ("png", "jpg") and max(facts["width"], facts["height"]) <= SIDE and len(data) <= BYTES and clear == facts["alpha"]:
            return bytes(data), "image/png" if facts["kind"] == "png" else "image/jpeg", facts
        if max(facts["width"], facts["height"]) > SIDE:
            self.note(f"{name} was {facts['width']} x {facts['height']} pixels and is now at most {SIDE} wide.")
        lanes = [f"{path}:{i}:+" for i in range(4 if clear else 3)]
        out = self.bake(lanes, colour)
        return out, mime(out), facts

    def pixels(self, data, name="The picture"):
        """(width, height, RGBA bytes) of a picture of any kind."""
        path, facts = self.put(data, name)
        check(max(facts["width"], facts["height"]) <= SIDE, f"{name} is larger than {SIDE} pixels.")
        self.count += 1
        rows = self.folder / f"r{self.count}.rows"
        made = self.run("bake", rows, "colour", SIDE, *(f"{path}:{i}:+" for i in range(4)))
        raw, line, out = rows.read_bytes(), made["width"] * made["channels"], bytearray()
        rows.unlink()
        Path(f"{rows}.jpg").unlink(missing_ok=True)
        before = bytes(line)
        for y in range(made["height"]):
            row = unfiltered(raw[y * (line + 1)], raw[y * (line + 1) + 1:(y + 1) * (line + 1)], before, made["channels"])
            out += row
            before = row
        if made["channels"] != 4:
            wide = bytearray(b"\xff" * (made["width"] * made["height"] * 4))
            for k in range(3):
                wide[k::4] = out[k % made["channels"]::made["channels"]]
            out = wide
        return made["width"], made["height"], bytes(out)

    def note(self, text):
        if text not in self.notes:
            self.notes.append(text)

    def bake(self, lanes, colour=False):
        """A PNG whose channels come from files. Each is PATH:CHANNEL:+ or :- for the opposite, or =VALUE."""
        side = SIDE
        while True:
            self.count += 1
            rows = self.folder / f"r{self.count}.rows"
            made = self.run("bake", rows, "colour" if colour else "map", side, *lanes)
            photo = Path(f"{rows}.jpg")
            out = png(made["width"], made["height"], made["channels"], rows.read_bytes())
            rows.unlink()
            if made["photo"]:
                small = photo.read_bytes()
                photo.unlink()
                if len(out) > PHOTO and len(small) < len(out) / 2:
                    return small
            if len(out) <= BYTES:
                return out
            side = max(made["width"], made["height"]) // 2
            self.note(f"A picture with transparency was over 30 MiB as PNG and is now {side} pixels wide.")


# ---- Which map is which --------------------------------------------------------

ROLES = {
    "base": "basecolor basecolour albedo diffuse diff color colour col base bc alb dif rgb",
    "normal": "normal normals nrm nor norm nrml normalmap normalgl normaldx normalopengl normaldirectx",
    "rough": "roughness rough rgh roughnessmap", "gloss": "gloss glossiness smoothness glossy smooth",
    "metal": "metallic metal metalness met metallicmap metalnessmap", "ao": "ao occlusion ambientocclusion occ mixedao ambient",
    "glow": "emissive emission emit glow emissivecolor emissioncolor selfillum illum", "opacity": "opacity alpha transparency cutout opac",
    "orm": "orm arm occlusionroughnessmetallic aoroughmetal aorm", "rma": "rma", "mra": "mra", "gltf": "metallicroughness metalrough metalroughness roughmetal roughnessmetallic",
    "unity": "metallicsmoothness metallicgloss", "hdrp": "maskmap mask",
    "height": "height disp displacement heightmap displace parallax bump bmp", "specular": "specular spec reflection reflectivity specularlevel ior",
}
WORDS = {word: role for role, words in ROLES.items() for word in words.split()}
LETTERS = {"d": "base", "n": "normal", "r": "rough", "m": "metal", "e": "glow", "a": "base", "o": "ao", "h": "height", "s": "specular"}
NOISE = re.compile(r"^(?:\d{1,2}k|\d{2,5}(?:x\d{2,5})?|\d{1,3}bit|png|jpe?g|tga|webp|exr|srgb|raw|linear|utility|map|tex|texture|u\d+|v\d+|t|gl|dx|opengl|directx|ogl|d3d)$")
# How each role is called in answers.
CALLED = {"base": "base colour", "normal": "normals", "rough": "roughness", "gloss": "gloss", "metal": "metal", "ao": "ambient occlusion", "glow": "glow",
          "opacity": "opacity", "orm": "occlusion, roughness and metal in one", "rma": "roughness, metal and occlusion in one", "mra": "metal, roughness and occlusion in one",
          "gltf": "roughness and metal in one", "unity": "metal and smoothness in one", "hdrp": "a mask map", "height": "height", "specular": "specular"}
UNUSED = ("height", "specular")


def words(stem):
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+[a-zA-Z]*", stem)]


def role(name):
    """(what the picture belongs to, its role or None, is it a DirectX normal map)"""
    parts = [w for w in re.split(r"[^A-Za-z0-9]+", Path(name).stem) if w]
    flat = [w.lower() for w in parts]
    directx = any(w in ("dx", "directx", "d3d") for w in flat) or bool(re.search(r"(?i)normal_?(?:dx|directx)", Path(name).stem))
    end = len(flat)
    while end > 1 and NOISE.match(flat[end - 1]):
        end -= 1
    # The longest run of words at the end that names a role: Base_Color, ambient-occlusion, metallic_roughness.
    for size in (3, 2, 1):
        if size <= end and (found := WORDS.get("".join(flat[end - size:end]))):
            return "_".join(flat[:end - size]), found, directx
    # RustedIronBaseColor has its role after small letters.
    small = words(parts[end - 1]) if parts else []
    for size in (3, 2, 1):
        if size <= len(small) and (found := WORDS.get("".join(small[-size:]))):
            return "_".join([*flat[:end - 1], "".join(small[:-size])]).strip("_"), found, directx
    if end > 1 and flat[end - 1] in LETTERS:
        return "_".join(flat[:end - 1]), LETTERS[flat[end - 1]], directx
    return "_".join(flat[:end]), None, directx


def family(names, lead):
    """The maps that belong to the picture `lead`, as {role: name}, and is its normal map made for DirectX?"""
    own, kind, _ = role(lead)
    found = {kind or "base": lead}
    turned = {}
    for name in sorted(names):
        base, what, directx = role(name)
        if base == own and what:
            turned[name] = directx
            old = found.get(what)
            # OpenGL normals are what the players expect. Otherwise the named file and then the first one wins.
            if old is None or what == "normal" and name != lead and old != lead and turned.get(old) and not directx:
                found[what] = name
    normal = found.get("normal")
    return found, bool(normal) and role(normal)[2]


def surface(shop, maps, directx=False, called=lambda role: role):
    """Bake maps, {role: bytes}, into the pictures of a glTF material: {slot: (bytes, MIME)} and what each became.

    Slots are base, orm, normal and glow. `orm` holds occlusion, roughness and metal in red, green and blue."""
    out, used = {}, []
    paths = {}
    for key, data in maps.items():
        if key not in UNUSED:
            paths[key] = shop.put(data, called(key))
    if "base" in paths and "opacity" in paths:
        path, own = paths["opacity"]
        lane = 3 if own["alpha"] and own["gray"] and own["mean"][0] in (0, 1) else "l"
        base = paths["base"][0]
        out["base"] = shop.bake([*(f"{base}:{i}:+" for i in range(3)), f"{path}:{lane}:+"], True), "image/png"
        used += ["base", "opacity"]
    elif "base" in paths:
        out["base"] = shop.ready(maps["base"], called("base"))[:2]
        used.append("base")
    if "glow" in paths:
        out["glow"] = shop.ready(maps["glow"], called("glow"), alpha=False)[:2]
        used.append("glow")
    if "normal" in paths:
        path, own = paths["normal"]
        if directx:
            made = shop.bake([f"{path}:0:+", f"{path}:1:-", f"{path}:2:+"])
            out["normal"] = made, mime(made)
        else:
            out["normal"] = shop.ready(maps["normal"], called("normal"), colour=False, alpha=False)[:2]
        used.append("normal")
    lanes, whole = ["=255", "=255", "=0"], None
    for key, order in (("orm", (0, 1, 2)), ("rma", (2, 0, 1)), ("mra", (2, 1, 0)), ("gltf", (None, 1, 2)), ("unity", (None, "3-", 0)), ("hdrp", (1, "3-", 0))):
        if key in paths:
            for i, lane in enumerate(order):
                if lane is not None:
                    lanes[i] = f"{paths[key][0]}:{str(lane)[0]}:{'-' if '-' in str(lane) else '+'}"
            whole = key if key in ("orm", "gltf") and len(paths.keys() & {"rough", "gloss", "metal", "ao"}) == 0 else None
            used.append(key)
            break
    for key, i, sign in (("gloss", 1, "-"), ("rough", 1, "+"), ("metal", 2, "+"), ("ao", 0, "+")):
        if key in paths:
            lanes[i] = f"{paths[key][0]}:l:{sign}"
            used.append(key)
    if whole:
        out["orm"] = shop.ready(maps[whole], called(whole), colour=False, alpha=False)[:2]
    elif any(not lane.startswith("=") for lane in lanes):
        made = shop.bake(lanes)
        out["orm"] = made, mime(made)
    return out, used, {"rough": not lanes[1].startswith("="), "metal": not lanes[2].startswith("="), "ao": not lanes[0].startswith("=")}
