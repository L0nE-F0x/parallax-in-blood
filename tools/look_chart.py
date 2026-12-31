"""One chart for the look of a game: the same colours, light and moment in the
desktop player and in the browser, measured patch by patch.

    python3 tools/look_chart.py OUT [--lights day,dusk,night,indoor] [--size 1280x720]

OUT gets one PNG per player and light, and the table goes to stdout. Needs a
GPU and Chrome. tools/test_look.py runs it as a test.
"""
import argparse
import json
from math import cos, radians, sqrt, tan
from pathlib import Path
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import game_starter  # noqa: E402
import game_tools  # noqa: E402
import model_kit  # noqa: E402
import project_mcp as pm  # noqa: E402
import starter_games  # noqa: E402

LIGHTS = ("day", "dusk", "night", "indoor")
LIMIT = 6       # of 255, per channel and patch
TICK = 600      # The first words on the screen are gone by then.
HEIGHT, DISTANCE, LENS = 5, 12, 60
TILT = 50
CARD = {"shape": "box", "size": [1.5, 1.5, .1], "at": [0, .75, 0], "rotate": [-TILT, 0, 0], "roughness": .8}
MODELS = {
    "Card": [{**CARD, "color": "#ffffff"}],
    "Ball": [{"shape": "sphere", "size": [1.6, 1.6, 1.6], "at": [0, .8, 0], "segments": 48, "color": "#ffffff", "roughness": .6}],
    "Metal": [{"shape": "sphere", "size": [1.6, 1.6, 1.6], "at": [0, .8, 0], "segments": 48, "color": "#c9d3e0",
               "metallic": 1, "roughness": .3}],
    "Wall": [{"shape": "box", "size": [3, 3.4, .4], "at": [0, 1.7, 0], "color": "#8d9db3", "roughness": .8}],
}
# Name, model, x, z, tint. The camera looks along -Z from the front.
THINGS = (
    ("white", "Card", -8, 3, None), ("grey", "Card", -6, 3, "#777777"), ("red", "Card", -4, 3, "#d8433a"),
    ("yellow", "Card", -2, 3, "#f2b632"), ("green", "Card", 0, 3, "#3fa35a"), ("blue", "Card", 2, 3, "#2f6fd0"),
    ("violet", "Card", 4, 3, "#8a4fc0"), ("skin card", "Card", 6, 3, "#f0c3a0"),
    ("skin", "Ball", -6, -1, "#f0c3a0"), ("dark skin", "Ball", -3, -1, "#8d5a3b"), ("metal", "Metal", 0, -1, None),
    ("wall", "Wall", 3, -1, None), ("grey in shadow", "Card", 5, -3, "#777777"),
)


# What hides the player at x=0, z=0 from a camera in front and above: models
# and their places. Each needs a round window, and must stay whole elsewhere.
PILL = 1.6  # metres, the height of the plain player
COVERS = {
    "tree": ({"Tree": starter_games.TREE}, [("Tree", "scenery", 0, 2, 1.4), ("Tree", "scenery", -5, -2, 1.4), ("Tree", "scenery", 5, -3, 1.2)]),
    "hedge": ({"Hedge": [{"shape": "rounded_box", "size": [16, 1.9, 1], "at": [0, .95, 0], "color": "#3f8f4f", "bevel": .25, "roughness": .9}]},
              [("Hedge", "wall", 0, 1, 1)]),
    "roof": ({"Roof": [{"shape": "box", "size": [6, .25, 5], "at": [0, 2.55, 0], "color": "#c4553d", "roughness": .8},
                       *({"shape": "box", "size": [.25, 2.5, .25], "at": [x, 1.25, z], "color": "#8a6242"} for x in (-2.8, 2.8) for z in (-2.3, 2.3))]},
             [("Roof", "scenery", 0, 0, 1)]),
    "nothing": ({}, []),
}


# The same idea from the kit: one shared texture, and a visor with a material of its own that glows.
KIT = [{"shape": "rounded_box", "size": [1, .9, .8], "at": [0, .75, 0], "color": "#f4f4f0", "bevel": .12, "roughness": .5},
       {"shape": "rounded_box", "size": [.9, .6, .7], "at": [0, 1.5, 0], "color": "#ff8a2a", "bevel": .1, "roughness": .5},
       {"shape": "box", "size": [.7, .3, .06], "at": [0, 1.55, .36], "color": "#35e0d0", "glow": .8}]


def toy():
    """A robot from an exporter that writes one plain material for each colour, no texture, and an
    antenna that glows. The desktop packs such colours into a palette and once kept only the first."""
    boxes = (((.7, .7, .6), (0, .8, 0), "#f4f4f0", 0), ((.8, .6, .7), (0, 1.45, 0), "#ff8a2a", 0), ((.5, .16, .06), (0, 1.5, .36), "#35e0d0", .8),
             ((.24, .45, .3), (-.2, .22, 0), "#2f6fd0", 0), ((.24, .45, .3), (.2, .22, 0), "#8a4fc0", 0))
    data, views, accessors, prims, mats = b"", [], [], [], []

    def add(raw, target, **more):
        nonlocal data
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(raw), "target": target})
        accessors.append({"bufferView": len(views) - 1, **more})
        data += raw
        return len(accessors) - 1
    for size, at, color, glow in boxes:
        points, normals, corners = [], [], []
        for axis in range(3):
            for side in (-1, 1):
                a, b = (axis + 1) % 3, (axis + 2) % 3
                for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    p, n = [0] * 3, [0] * 3
                    p[axis], p[a], p[b], n[axis] = side, i, j, side
                    points.append([at[k] + p[k] * size[k] / 2 for k in range(3)])
                    normals.append(n)
                first = len(points) - 4
                corners += [first + k for k in ((0, 1, 2, 0, 2, 3) if side > 0 else (0, 2, 1, 0, 3, 2))]
        flat = lambda rows: struct.pack(f"<{len(rows) * 3}f", *(v for row in rows for v in row))
        ink = [model_kit.linear(c) for c in model_kit.rgb(color)]
        mats.append({"pbrMetallicRoughness": {"baseColorFactor": [*ink, 1], "metallicFactor": 0, "roughnessFactor": .6},
                     **({"emissiveFactor": [c * glow for c in ink]} if glow else {})})
        prims.append({"attributes": {
            "POSITION": add(flat(points), 34962, componentType=5126, count=24, type="VEC3",
                            min=[min(p[k] for p in points) for k in range(3)], max=[max(p[k] for p in points) for k in range(3)]),
            "NORMAL": add(flat(normals), 34962, componentType=5126, count=24, type="VEC3")},
            "indices": add(struct.pack("<36H", *corners), 34963, componentType=5123, count=36, type="SCALAR"), "material": len(mats) - 1})
    doc = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "meshes": [{"primitives": prims}],
                      "materials": mats, "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(data)}]}).encode()
    doc += b" " * (-len(doc) % 4)
    return (struct.pack("<III", 0x46546C67, 2, 28 + len(doc) + len(data)) + struct.pack("<II", len(doc), 0x4E4F534A) + doc
            + struct.pack("<II", len(data), 0x004E4942) + data, model_kit.placement(1.75))


def build(folder, parts, title, places, ready=None, look="cinematic", **settings):
    """Write a game project from models and a function that places them."""
    models = dict(ready or {})
    for name, made in parts.items():
        data, report = model_kit.package(name, made)
        models[name] = data, report["place"]
    level = starter_games.Level(models)
    places(level)
    ops = level.finish({0: title, 1: "Stand still"}, **{
        "win": ["goal"], "bound_x": 0, "bound_z": 0, "music": "none", "sky_top": "#3f86d8", "sky_horizon": "#cfe6f7", "fog": 20, **settings})
    (folder / "models").mkdir(parents=True)
    names = list(game_starter.write_models(folder / "models", models))
    (folder / "scene.pxs").write_bytes(game_starter.scene(title, ops, len(models)))
    keys = ["model", "second", *(f"asset{i}" for i in range(2, 24))]
    (folder / "parallax.json").write_text(json.dumps({
        "schema": 1, "project": "lookchart", "world": "grid", "look": look, "play": "game", "engine_version": "0.1.0",
        "blood_toolchain": "0.0.24", "min_opengl": "4.1", "sdk_packages": [], "scene": "scene.pxs",
        **dict(zip(keys, names))}), encoding="ascii")
    return pm.Project(folder)


def project(folder, light, style="plain", **settings):
    """The chart: a game that never moves, with the player beside the cards."""
    def places(level):
        level.put("Ball", 9, 3, "Player", role="player", tint="#777777")
        for name, model, x, z, tint in THINGS:
            level.put(model, x, z, name, **({"tint": tint} if tint else {}))
        level.put("Card", -20, 30, "Goal", role="goal")
        level.put("Card", 20, 30, "Hazard", role="hazard")
    return build(folder, MODELS, "Look chart", places, **{
        "camera": "fixed", "camera_height": HEIGHT * 10, "camera_distance": DISTANCE * 10, "camera_fov": LENS, "ground": "#8a9a6b",
        "ground_style": style, "accent": "#35e0d0", "light": light, **settings})


def hidden(folder, cover, hero=None, **settings):
    """The player stands behind something. `hero` is a finished model, else a magenta pill."""
    parts, things = COVERS[cover]
    pill = {"Hero": [{"shape": "capsule", "size": [.8, PILL, .8], "at": [0, PILL / 2, 0], "color": "#ff20c0", "roughness": .7}]}

    def places(level):
        level.put("Hero", 0, 0, "Player", role="player")
        for model, role, x, z, size in things:
            level.put(model, x, z, "", size=size, **({} if role == "scenery" else {"role": role}))
        level.put("Hazard", -30, 40, "Goal", role="goal")
        level.put("Hazard", 30, 40, "Hazard", role="hazard")
    return build(folder, {**({} if hero else pill), **parts, "Hazard": MODELS["Card"]}, "Behind the " + cover, places,
                 {"Hero": hero} if hero else None, **{
                     "camera": "follow", "camera_lag": 0, "camera_height": 75, "camera_distance": 85, "camera_fov": 46,
                     "ground": "#86b85a", "ground_style": "meadow", "accent": "#ffd45a", "light": "day", **settings})


def street(folder, light, dark=100, **settings):
    """Lamps over a floor: a fire, a street lamp, a blue beam from the side and one that is hidden."""
    post = [{"shape": "cylinder", "size": [.2, 3, .2], "at": [0, 1.5, 0], "color": "#333333", "roughness": .7},
            {"shape": "box", "size": [.5, .4, .5], "at": [0, 3, 0], "color": "#fff0b0", "roughness": .5}]

    def places(level):
        level.put("Ball", -2, 3, "Player", role="player", tint="#777777")
        for x, z in ((-6, 0), (0, -3), (6, 0)):
            level.put("Post", x, z, "Lamp")
        for x in range(-8, 9, 4):
            level.put("Wall", x, -8)
        level.put("Card", -20, 30, "Goal", role="goal")
        level.put("Card", 20, 30, "Hazard", role="hazard")
    game = build(folder, {**{k: MODELS[k] for k in ("Ball", "Card", "Wall")}, "Post": post}, "Lamps", places, **{
        "camera": "fixed", "camera_height": HEIGHT * 10, "camera_distance": DISTANCE * 10, "camera_fov": LENS, "ground": "#8a9a6b",
        "ground_style": "plain", "light": light, "dark": dark, **settings})
    fire, lamp, beam = (p["id"] for p in game.scene.instances if p.get("name") == "Lamp")
    game.scene.apply([{"op": "lamp", "id": fire, "colour": "#ff9040", "reach": 70, "height": 95, "flicker": 40},
                      {"op": "lamp", "id": lamp, "reach": 90, "strength": 150, "height": 95},
                      {"op": "lamp", "id": beam, "colour": "#60a0ff", "reach": 120, "strength": 300, "height": 95, "cone": 70, "tilt": 50}],
                     len(game.slots))
    (folder / "scene.pxs").write_bytes(game.scene.encode())
    return pm.Project(folder)


def pools(size):
    """The floor in the middle of each light of street(), at two more distances, and far from all of them."""
    found = {}
    for name, x, z in (("under the lamp", .8, -2.2), ("3 m away", 2.8, -2), ("5 m away", 2, 2.2), ("fire", -6.8, 1), ("beam", 6, 3), ("dark", -13, -6)):
        px, py, k = pixel(x, 0, z, size)
        found[name] = tuple(round(v) for v in (px - .3 * k, py - .2 * k, px + .3 * k, py + .2 * k))
    return found


def pixel(x, y, z, size, view=(HEIGHT, DISTANCE, LENS)):
    """Where a point of the level is in the picture of the resting camera, which looks at the origin."""
    height, distance, lens = view
    away = sqrt(height ** 2 + distance ** 2)
    up, back = height / away, distance / away
    dy, dz = y - height, z - distance
    deep = -dy * up - dz * back
    k = size[1] / 2 / tan(radians(lens) / 2) / deep
    return size[0] / 2 + x * k, size[1] / 2 - (dy * back - dz * up) * k, k


def patches(size):
    """Name to a rectangle of pixels well inside one colour."""
    found = {}
    for name, model, x, z, _ in THINGS:
        if model == "Card":
            high = 1.5 * cos(radians(TILT)) / 2 + .03
            px, py, k = pixel(x, high, z + .03, size)
            found[name] = px, py, .45 * k, .38 * k
        elif model != "Wall":
            # The middle of a ball, from its lit to its darker side.
            px, py, k = pixel(x, .8, z, size)
            found[name] = px, py, .36 * k, .36 * k
        else:
            px, py, k = pixel(x, 1.7, z + .2, size)
            found[name] = px, py, 1.1 * k, 1.1 * k
    for name, x, z, r in (("ground", -3, 6, .7), ("ground in shadow", 5.6, -1.7, .28), ("far ground", -12, -26, 1.2)):
        px, py, k = pixel(x, 0, z, size)
        found[name] = px, py, r * k, r * k * .35
    w, h = size
    top = pixel(0, 0, -100000, size)[1]
    found["sky low"] = .30 * w, top * .80, .05 * w, .02 * h
    found["sky"] = .30 * w, top * .30, .05 * w, .02 * h
    return {name: tuple(round(v) for v in (cx - rx, cy - ry, cx + rx, cy + ry)) for name, (cx, cy, rx, ry) in found.items()}


def means(png, size, where=None):
    w, h = size
    data = pm.review.rgb(png, w, h)
    out = {}
    for name, (x0, y0, x1, y1) in (where or patches(size)).items():
        pm.check(0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h, f"The patch {name} is outside the picture.")
        rows = [data[(y * w + x0) * 3:(y * w + x1) * 3] for y in range(y0, y1)]
        out[name] = tuple(sum(sum(r[c::3]) for r in rows) / ((x1 - x0) * (y1 - y0)) for c in range(3))
    return out


def shoot(light, size=(1280, 720), hosts=("desktop", "browser"), make=project, **settings):
    """Host name to PNG of the same tick."""
    draw = {"desktop": game_tools.native_frames, "browser": game_tools.browser_frames}
    with tempfile.TemporaryDirectory(prefix="px-look-") as tmp:
        folder = Path(tmp)
        game = make(folder / "game", light, **settings)
        payload, found = game_tools.pack(ROOT, game, folder)
        pm.check(not found, str(found))
        plan = folder / "plan.json"
        plan.write_text(json.dumps({"steps": [{"ticks": TICK + 60}]}), encoding="ascii")
        out = {}
        for host in hosts:
            (_, png), = draw[host](ROOT, game, payload, plan, 1, [str(TICK)], size, folder)
            out[host] = png
        return out


def compare(shots, size, where=None):
    """Rows of name, desktop colour, browser colour and the largest difference of a channel."""
    a, b = (means(shots[h], size, where) for h in ("desktop", "browser"))
    return [(name, a[name], b[name], max(abs(x - y) for x, y in zip(a[name], b[name]))) for name in a]


def body(size, tall):
    """The middle of a player who stands in the open, in hidden()."""
    px, py, k = pixel(0, .2 * tall, .1, size, (7.5, 8.5, 46))
    return {"hero": tuple(round(v) for v in (px - .16 * tall * k, py - .3 * tall * k, px + .16 * tall * k, py + .26 * tall * k))}


def windows(cover, size):
    """Patches of a picture of hidden(): the middle of the player, and the cover away from them."""
    view = 7.5, 8.5, 46
    away = {"tree": (-5, 2.45, -2, .3), "hedge": (-4, 1.9, .9, .25), "roof": (-2.1, 2.7, -.6, .3)}[cover]
    found = {}
    # The camera looks at .3 of the player's height.
    for name, (x, y, z, r) in (("player", (0, .95, .2, .2)), ("cover", away), ("feet", (1.6, 0, .3, .1))):
        px, py, k = pixel(x, y - .3 * PILL, z, size, view)
        found[name] = tuple(round(v) for v in (px - r * k, py - r * k * .7, px + r * k, py + r * k * .7))
    return found


def table(rows):
    ink = lambda c: " ".join(f"{v:5.1f}" for v in c)
    return "\n".join(f"{name:17} {ink(a)}  |  {ink(b)}  |  {d:5.1f}{'  !' if d > LIMIT else ''}" for name, a, b, d in rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--lights", default=",".join(LIGHTS))
    p.add_argument("--style", default="plain")
    p.add_argument("--size", default="1280x720")
    p.add_argument("--covers", action="store_true", help="draw the player behind a tree, a hedge and a roof instead")
    p.add_argument("--hero", type=Path, help="a character's GLB for --covers")
    args = p.parse_args()
    size = tuple(map(int, args.size.split("x")))
    args.out.mkdir(parents=True, exist_ok=True)
    if args.covers:
        hero = args.hero and (args.hero.read_bytes(), {"height": 2, "scale": 85})
        for cover in list(COVERS)[:3]:
            for host, png in shoot(cover, size, make=hidden, hero=hero).items():
                (args.out / f"{cover}-{host}.png").write_bytes(png)
        return 0
    worst = 0
    for light in args.lights.split(","):
        shots = shoot(light, size, style=args.style)
        for host, png in shots.items():
            (args.out / f"{light}-{args.style}-{host}.png").write_bytes(png)
        rows = compare(shots, size)
        worst = max(worst, *(r[3] for r in rows))
        print(f"{light}, {args.style}: desktop | browser | largest difference\n{table(rows)}\n", flush=True)
    print(f"worst patch {worst:.1f} of 255, limit {LIMIT}")
    return worst > LIMIT


if __name__ == "__main__":
    sys.exit(main())
