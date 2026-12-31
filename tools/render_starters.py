"""Bake shaders/starters.png, the pictures of the finished games in the
Hub. The engine plays each game with its own pilot and one frame of that run is
used, so the pictures always show the real thing. Needs a GPU:

    python3 tools/render_starters.py shaders/starters.png
"""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import starter_games  # noqa: E402

# The tick with the most to see in the run of the pilot with seed 3.
MOMENT = {"valley": 2700, "escape": 1200, "arena": 1700, "climb": 2300, "runner": 2300, "wide": 6900}
SIZE = (2560, 1440)
# The middle without scores, hearts and captions, 16:9 and twice as large as its place.
LEFT, TOP, WIDTH, HEIGHT = 640, 360, 1280, 720
STEP = 2


def rows(path):
    """The lines of an 8 bit RGB or RGBA PNG, and the bytes per pixel."""
    data = path.read_bytes()
    at, packed = 8, b""
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + size]
        if kind == b"IHDR":
            width, height, bits, color, _, _, lace = struct.unpack(">IIBBBBB", body)
            if (width, height) != SIZE or bits != 8 or color not in (2, 6) or lace:
                raise SystemExit(f"{path.name}: an unexpected kind of picture")
            pixel = 3 if color == 2 else 4
        if kind == b"IDAT":
            packed += body
        at += size + 12
    raw = zlib.decompress(packed)
    line, before = width * pixel, bytearray(width * pixel)
    for y in range(height):
        how = raw[y * (line + 1)]
        now = bytearray(raw[y * (line + 1) + 1:(y + 1) * (line + 1)])
        if how == 1:
            for i in range(pixel, line):
                now[i] = (now[i] + now[i - pixel]) & 255
        elif how == 2:
            now = bytearray((a + b) & 255 for a, b in zip(now, before))
        elif how == 3:
            for i in range(line):
                now[i] = (now[i] + ((now[i - pixel] if i >= pixel else 0) + before[i]) // 2) & 255
        elif how == 4:
            for i in range(line):
                a, b, c = (now[i - pixel], before[i], before[i - pixel]) if i >= pixel else (0, before[i], 0)
                da, db, dc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                now[i] = (now[i] + (a if da <= db and da <= dc else b if db <= dc else c)) & 255
        before = now
        yield now, pixel


def shrink(path):
    """The chosen part at half its size, as lines of RGB."""
    out, total = [], None
    for y, (line, pixel) in enumerate(rows(path)):
        if not TOP <= y < TOP + HEIGHT:
            continue
        if total is None:
            total = [0] * (WIDTH // STEP * 3)
        for c in range(3):
            part = line[LEFT * pixel + c:(LEFT + WIDTH) * pixel:pixel]
            sums = map(sum, zip(*(part[k::STEP] for k in range(STEP))))
            total[c::3] = [t + s for t, s in zip(total[c::3], sums)]
        if (y - TOP) % STEP == STEP - 1:
            out.append(bytes(t // (STEP * STEP) for t in total))
            total = None
    return out


def write(path, lines):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    head = struct.pack(">IIBBBBB", len(lines[0]) // 3, len(lines), 8, 2, 0, 0, 0)
    packed = b"".join(b"\1" + bytes([*line[:3], *((a - b) & 255 for a, b in zip(line[3:], line))]) for line in lines)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(packed, 9)) + chunk(b"IEND", b""))


def run(*command):
    env = dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy")
    subprocess.run([str(c) for c in command], cwd=ROOT, env=env, check=True, stdout=subprocess.DEVNULL)


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    parts = []
    with tempfile.TemporaryDirectory(prefix=".starters-", dir=ROOT) as tmp:
        for game in starter_games.GAMES:
            root = Path(tmp) / game
            run(sys.executable, "-I", "-B", "tools/px.py", "new", root, "--template", game, "--world", "grid", "--look", "cinematic")
            doc = json.loads((root / "parallax.json").read_text())
            models = [root / doc[key] for key in ["model", "second", *(f"asset{i}" for i in range(2, 24))] if key in doc]
            world = ["--world", f"1={root / 'scene.world'}"] if (root / "scene.world").exists() else []
            if game == "wide":
                # The picture shows this walk at this moment.
                (root / "plan.json").write_text(json.dumps(starter_games.walk(MOMENT[game])))
            else:
                run("bin/play", "pack", root / "scene.pxs", *models, *world, "--out", root / "game.bin")
                run("bin/play", "pilot", root / "game.bin", "--style", "careful", "--seed", 3, "--plan-out", root / "plan.json", *world)
            (root / "frames").mkdir()
            run("bin/parallax", "--game-replay", root, "--plan", root / "plan.json", "--frames", MOMENT[game],
                "--out", root / "frames", "--size", "%dx%d" % SIZE)
            parts.append(shrink(root / f"frames/{MOMENT[game]}.png"))
            print(game)
    parts += [[bytes(WIDTH // STEP * 3)] * (HEIGHT // STEP)] * (-len(parts) % 2)
    write(Path(sys.argv[1]), [a + b for i in range(0, len(parts), 2) for a, b in zip(parts[i], parts[i + 1])])


if __name__ == "__main__":
    main()
