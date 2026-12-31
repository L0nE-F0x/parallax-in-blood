"""Maps of Tiled and LDtk, and tables in CSV or JSON, as one list of things with a place.

The files are untrusted, so tools/map_tools.py runs this in a process of its own. A thing has a kind (class, tile or
name), a key that stays the same when the file is saved again, a place in tiles from the top left corner of the map with
y downwards, a clockwise turn, a size in tiles, and the properties that somebody gave it.
"""
import array
import base64
import csv
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import sys
import xml.etree.ElementTree as ET
import zlib

if __package__:
    from .adopt_glb import check
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from adopt_glb import check

LIMIT, CELLS, THINGS, KINDS = 64 << 20, 16 << 20, 20000, 400
PLACE = {"x", "y", "z", "height", "yaw", "rotation", "turn", "group", "id", "name", "kind", "model", "slot", "type", "class"}


def key_of(text):
    """The same word for "Oak Tree", "oak_tree" and "oak-tree"."""
    return re.sub(r"[^0-9a-z]+", "", str(text).lower())


def number(value, what, usual=None):
    if value in (None, "") and usual is not None:
        return usual
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what} is {str(value)[:40]!r}, and it must be a number.") from None
    check(math.isfinite(out) and abs(out) < 1e9, f"{what} is out of range.")
    return out


def whole(value, what, low, high, usual=None):
    out = number(value, what, usual)
    check(out == int(out) and low <= out <= high, f"{what} must be a whole number from {low} to {high}.")
    return int(out)


class Found:
    """What a file holds. Only the kinds that somebody wants are listed one by one."""

    def __init__(self, wanted):
        self.wanted, self.counts, self.words, self.things, self.lost = set(wanted), {}, {}, [], {}

    def want(self, kind, count=1):
        key = key_of(kind)
        if key not in self.words:
            check(len(self.words) < KINDS, f"The file has more than {KINDS} kinds of things. Give the tiles that matter a class, and put the rest on another layer.")
            self.words[key] = str(kind)[:80]
        self.counts[key] = self.counts.get(key, 0) + count
        return key in self.wanted

    def add(self, kind, key, x, y, turn=0.0, size=None, **more):
        if self.want(kind):
            check(len(self.things) < THINGS, f"The file places more than {THINGS} things. Split the map.")
            self.things.append({"kind": key_of(kind), "key": str(key)[:80], "x": x, "y": y, "turn": turn, **({"size": size} if size else {}), **{k: v for k, v in more.items() if v}})

    def lose(self, what, count=1):
        self.lost[what] = self.lost.get(what, 0) + count


def inflate(raw, method, limit):
    try:
        if method == "zlib" or method == "gzip":
            out = zlib.decompressobj(47).decompress(raw, limit + 1)
        elif method == "zstd":
            try:
                from compression import zstd
            except ImportError:
                raise ValueError("The tiles are packed with zstd. Set the tile layer format of the map to CSV or zlib in Tiled.") from None
            out = zstd.ZstdDecompressor().decompress(raw, limit + 1)
        else:
            check(not method, f"The tiles are packed with {str(method)[:20]}. Set the tile layer format of the map to CSV in Tiled.")
            out = raw
    except (zlib.error, EOFError) as error:
        raise ValueError("A tile layer is damaged. Save the map again.") from error
    except Exception as error:
        if type(error).__name__ != "ZstdError":
            raise
        raise ValueError("A tile layer is damaged. Save the map again.") from error
    check(len(out) == limit, "A tile layer has not as many tiles as its size says. Save the map again.")
    return out


def cells(data, encoding, method, wide, tall):
    check(0 <= wide <= 1 << 16 and 0 <= tall <= 1 << 16 and wide * tall <= CELLS, "A tile layer is larger than 4,096 by 4,096 tiles.")
    if encoding == "base64":
        try:
            raw = base64.b64decode("".join(str(data or "").split()), validate=True)
        except ValueError:
            raise ValueError("A tile layer is damaged. Save the map again.") from None
        out = array.array("I", inflate(raw, method, wide * tall * 4))
        if sys.byteorder == "big":
            out.byteswap()
        return out
    if isinstance(data, str):
        data = data.replace("\n", "").split(",") if data.strip() else []
    check(isinstance(data, list) and len(data) == wide * tall, "A tile layer has not as many tiles as its size says. Save the map again.")
    try:
        return array.array("I", map(int, data))
    except (ValueError, TypeError, OverflowError):
        raise ValueError("A tile layer is damaged. Save the map again.") from None


# ---- Tiled: TMX and TMJ become the same dictionaries -----------------------------

def tree(raw, what):
    check(not re.search(rb"<!(?:DOCTYPE|ENTITY)", raw), f"{what} declares entities, which no Tiled file does.")
    try:
        return ET.fromstring(raw)
    except (ET.ParseError, LookupError, ValueError) as error:
        raise ValueError(f"{what} is cut off or damaged ({str(error)[:60]}). Save it again.") from None


def typed(node):
    out = {}
    for row in node.findall("properties/property"):
        value, kind = row.get("value", row.text or ""), row.get("type", "string")
        if kind in ("int", "float"):
            value = number(value, f"The property {row.get('name', '')[:40]}")
            value = int(value) if value == int(value) else value
        elif kind == "bool":
            value = value == "true"
        elif kind == "class":
            continue
        out[row.get("name", "")] = value
    return out


def listed(rows):
    return {str(p.get("name", "")): p.get("value") for p in rows or () if isinstance(p, dict) and not isinstance(p.get("value"), (dict, list))}


def tileset_xml(node):
    tiles = {int(t.get("id", 0)): {"kind": t.get("class") or t.get("type") or "", "props": typed(t), "image": (t.find("image").get("source", "") if t.find("image") is not None else "")}
             for t in node.findall("tile")}
    return {"name": node.get("name", ""), "tiles": tiles, "wide": number(node.get("tilewidth"), "A tile width", 0), "tall": number(node.get("tileheight"), "A tile height", 0)}


def tileset_json(doc):
    tiles = {int(t.get("id", 0)): {"kind": t.get("class") or t.get("type") or "", "props": listed(t.get("properties")), "image": t.get("image") or ""} for t in doc.get("tiles") or () if isinstance(t, dict)}
    return {"name": str(doc.get("name", "")), "tiles": tiles, "wide": number(doc.get("tilewidth"), "A tile width", 0), "tall": number(doc.get("tileheight"), "A tile height", 0)}


def layer_xml(node):
    out = {"name": node.get("name", ""), "hidden": node.get("visible") == "0", "dx": number(node.get("offsetx"), "An offset", 0), "dy": number(node.get("offsety"), "An offset", 0),
           "kind": node.get("class") or "", "props": typed(node)}
    if node.tag == "layer":
        data = node.find("data")
        check(data is not None, "A tile layer has no tiles. Save the map again.")
        parts = data.findall("chunk") or [data]
        out["parts"] = []
        for part in parts:
            source = node if part is data else part
            wide, tall = (whole(source.get(k), "The size of a layer", 0, 1 << 16) for k in ("width", "height"))
            rows = [t.get("gid", "0") for t in part.findall("tile")] if data.get("encoding") is None else part.text or ""
            out["parts"].append((whole(part.get("x"), "x", -1 << 24, 1 << 24, 0), whole(part.get("y"), "y", -1 << 24, 1 << 24, 0), wide, tall, rows, data.get("encoding"), data.get("compression")))
    elif node.tag == "objectgroup":
        out["objects"] = []
        for o in node.findall("object"):
            shape = next((s for s in ("polygon", "polyline", "text", "point", "ellipse") if o.find(s) is not None), "")
            out["objects"].append({**{k: o.get(k) for k in ("id", "name", "x", "y", "width", "height", "rotation", "gid", "template")}, "kind": o.get("class") or o.get("type") or "",
                                   "hidden": o.get("visible") == "0", "shape": shape, "props": typed(o)})
    elif node.tag == "group":
        out["layers"] = [layer_xml(n) for n in node if n.tag in ("layer", "objectgroup", "group", "imagelayer")]
    return out


def layer_json(doc):
    check(isinstance(doc, dict), "The map has a damaged layer. Save it again.")
    out = {"name": str(doc.get("name", "")), "hidden": doc.get("visible") is False, "dx": number(doc.get("offsetx"), "An offset", 0), "dy": number(doc.get("offsety"), "An offset", 0),
           "kind": doc.get("class") or "", "props": listed(doc.get("properties"))}
    kind = doc.get("type")
    if kind == "tilelayer":
        out["parts"] = [(whole(p.get("x"), "x", -1 << 24, 1 << 24, 0), whole(p.get("y"), "y", -1 << 24, 1 << 24, 0), whole(p.get("width"), "The size of a layer", 0, 1 << 16),
                         whole(p.get("height"), "The size of a layer", 0, 1 << 16), p.get("data"), doc.get("encoding"), doc.get("compression")) for p in doc.get("chunks") or [doc]]
    elif kind == "objectgroup":
        out["objects"] = []
        for o in doc.get("objects") or ():
            check(isinstance(o, dict), "The map has a damaged object. Save it again.")
            shape = next((s for s in ("polygon", "polyline", "text", "point", "ellipse") if o.get(s)), "")
            out["objects"].append({**{k: o.get(k) for k in ("id", "name", "x", "y", "width", "height", "rotation", "gid", "template")}, "kind": o.get("class") or o.get("type") or "",
                                   "hidden": o.get("visible") is False, "shape": shape, "props": listed(o.get("properties"))})
    elif kind == "group":
        out["layers"] = [layer_json(n) for n in doc.get("layers") or ()]
    return out


def beside(files, at, name):
    """A file that the map names, below the folder of the import."""
    path = PurePosixPath(str(name).replace("\\", "/"))
    parts = []
    for part in (at / path).parts:
        if part == "..":
            check(parts, f"The map names {path.name}, which lies outside the imports folder. Put it beside the map.")
            parts.pop()
        elif part != ".":
            parts.append(part)
    found = files.joinpath(*parts) if not path.is_absolute() else None
    if not found or not found.is_file():
        found = files / at / path.name
    check(found.is_file() and not found.is_symlink(), f"The map needs {path.name}, and it is not there. Put it beside the map in imports/.")
    check(found.stat().st_size <= LIMIT, f"{path.name} is larger than 64 MiB.")
    return found


class Rows:
    """Where the tiles of a map lie whose rows or columns are shifted by half a tile: hexagons, and the diamonds of a staggered map."""

    def __init__(self, head, view, wide, tall):
        self.wide, self.tall, self.hexes = wide, tall, view == "hexagonal"
        self.columns = (head.get("staggeraxis") or "y") == "x"
        self.even = (head.get("staggerindex") or "odd") == "even"
        side = number(head.get("hexsidelength"), "The side of a hexagon", 0) if self.hexes else 0
        check(0 <= side < (wide if self.columns else tall), "The side of a hexagon is longer than its tile. Check the settings of the map in Tiled.")
        self.across, self.down = (wide + side) / 2 if self.columns else wide, tall if self.columns else (tall + side) / 2
        # Hexagons are often drawn squashed. On the ground all six neighbours are one tile away.
        self.flat = (1 / wide, .75 ** .5 / self.down) if not self.columns else (.75 ** .5 / self.across, 1 / tall)
        endless = str(head.get("infinite")) in ("1", "True", "true")
        self.count = [0, 0] if endless else [whole(head.get(k), "The size of the map", 0, 1 << 20) for k in ("width", "height")]

    def shifted(self, n):
        return (n % 2 == 1) != self.even

    def tile(self, column, row, dx, dy):
        """The middle of a tile. dx and dy are the offset of its layer in pixels."""
        x, y = column * self.across + self.wide / 2, row * self.down + self.tall / 2
        if self.columns:
            y += self.tall / 2 if self.shifted(column) else 0
        else:
            x += self.wide / 2 if self.shifted(row) else 0
        return self.spot(x + dx, y + dy)

    def spot(self, x, y):
        """A place in pixels as one on the ground, in tiles. The middle of the first tile is at a half, as on a square map.

        Two hexagons beside each other are one tile apart. A staggered map shows squares from a corner: here they lie straight again.
        """
        if self.hexes:
            return (x - self.wide / 2) * self.flat[0] + .5, (y - self.tall / 2) * self.flat[1] + .5
        half, columns = .5 if self.even else 0, self.count[0]
        x, y = x / self.wide, y / self.tall
        if self.columns:
            return x + y - .5 - half, y - x + .5 - half + columns // 2
        return x + y - .5 - half, y - x + .5 + half + max(columns - 1, 0)

    def size(self, w, h):
        return (w * self.flat[0], h * self.flat[1]) if self.hexes else (w / self.tall, h / self.tall)

    def turned(self, gid):
        """Hexagons turn by 60 and by 120 degrees, each with a mark of its own. Both flips together are half a turn."""
        return (60 * (gid >> 29 & 1) + 120 * (gid >> 28 & 1) + 180 * (gid >> 30 == 3)) % 360

    def whole(self):
        """The size of the map in tiles."""
        columns, rows = self.count
        if not columns or not rows:
            return [0, 0]
        if not self.hexes:
            return [rows + columns // 2, rows + columns // 2] if self.columns else [columns + rows // 2, columns + (rows - 1) // 2]
        if self.columns:
            return [(columns - 1) * self.across * self.flat[0] + 1, rows + (.5 if columns > 1 else 0)]
        return [columns + (.5 if rows > 1 else 0), (rows - 1) * self.down * self.flat[1] + 1]


def tiled(raw, form, files, at, found):
    if form == "tmx":
        root = tree(raw, "The map")
        check(root.tag == "map", "This is no Tiled map.")
        head, layers = root.attrib, [layer_xml(n) for n in root if n.tag in ("layer", "objectgroup", "group", "imagelayer")]
        sets = [(whole(n.get("firstgid"), "firstgid", 1, 1 << 29), n.get("source"), n) for n in root.findall("tileset")]
    else:
        root = read_json(raw, "The map")
        check(isinstance(root, dict) and isinstance(root.get("layers"), list), "This Tiled file holds no map. Import the map, and keep its tileset beside it.")
        head, layers = root, [layer_json(n) for n in root["layers"]]
        sets = [(whole(n.get("firstgid"), "firstgid", 1, 1 << 29), n.get("source"), n) for n in root.get("tilesets") or () if isinstance(n, dict)]
    view = head.get("orientation") or "orthogonal"
    check(view in ("orthogonal", "isometric", "staggered", "hexagonal"), f"This is a {str(view)[:20]} map. Parallax reads orthogonal, isometric, staggered and hexagonal maps.")
    wide, tall = (max(number(head.get(k), "The size of a tile"), 1) for k in ("tilewidth", "tileheight"))
    # On an isometric map objects count both ways in tile heights.
    unit = (tall, tall) if view == "isometric" else (wide, tall)
    ground = Rows(head, view, wide, tall) if view in ("staggered", "hexagonal") else None
    tilesets = []
    for first, source, node in sets:
        if source:
            path = beside(files, at, source)
            data = path.read_bytes()
            node = tree(data, path.name) if data.lstrip()[:1] == b"<" else read_json(data, path.name)
        tilesets.append((first, tileset_json(node) if isinstance(node, dict) else tileset_xml(node)))
    tilesets.sort(key=lambda row: row[0])

    def tile(gid):
        """(kind, properties, tileset, is it mirrored) of a number in a layer."""
        plain = gid & 0x0fffffff
        row = next((r for r in reversed(tilesets) if r[0] <= plain), None)
        check(row, "The map uses a tile of a tileset that it does not name.")
        own = row[1]["tiles"].get(plain - row[0], {"kind": "", "props": {}, "image": ""})
        kind = own["props"].get("model") or own["kind"] or PurePosixPath(str(own["image"]).replace("\\", "/")).stem or f"{row[1]['name'] or 'tile'} {plain - row[0]}"
        return kind, own["props"], row[1], gid >> 29

    def walk(layers, dx, dy, props):
        for layer in layers:
            if layer["hidden"]:
                found.lose("hidden layers")
                continue
            x0, y0, common = dx + layer["dx"], dy + layer["dy"], {**props, **layer["props"]}
            if "layers" in layer:
                walk(layer["layers"], x0, y0, common)
            elif "parts" in layer:
                for px, py, columns, rows, data, encoding, method in layer["parts"]:
                    grid, kinds = cells(data, encoding, method, columns, rows), {}
                    counts = {}
                    for gid in grid:
                        counts[gid] = counts.get(gid, 0) + 1
                    counts.pop(0, None)
                    for gid, count in counts.items():
                        kind, own, _, turned = tile(gid)
                        if layer["kind"] and not own.get("model"):
                            kind = layer["kind"]
                        # A tile turned by Tiled has two of its three marks set.
                        turn = ground.turned(gid) if view == "hexagonal" else {0: 0, 5: 90, 6: 180, 3: 270}.get(turned, 0)
                        kinds[gid] = (kind, {**common, **own}, turn) if found.want(kind, count) else None
                        check(sum(counts[g] for g, k in kinds.items() if k) <= THINGS, f"The map places more than {THINGS} things. Split it, or leave the ground out of how.models.")
                    for n, gid in enumerate(grid) if any(kinds.values()) else ():
                        if kinds.get(gid):
                            kind, own, turn = kinds[gid]
                            column, row = px + n % columns, py + n // columns
                            x, y = ground.tile(column, row, x0, y0) if ground else (column + .5 + x0 / wide, row + .5 + y0 / tall)
                            found.things.append({"kind": key_of(kind), "key": f"{layer['name'] or 'Tiles'} {column}-{row}", "x": x, "y": y, "turn": turn,
                                                 "size": [1, 1], **({"props": own} if own else {})})
                    check(len(found.things) <= THINGS, f"The map places more than {THINGS} things. Split it.")
            elif "objects" in layer:
                for o in layer["objects"]:
                    if o["hidden"]:
                        found.lose("hidden objects")
                        continue
                    if o["template"]:
                        found.lose("objects from a template. Use Detach on them in Tiled")
                        continue
                    if o["shape"] in ("polygon", "polyline", "text"):
                        found.lose({"text": "texts"}.get(o["shape"], "outlines and lines"))
                        continue
                    what = f"Object {o['id']}"
                    x, y, w, h, turn = (number(o[k], f"{k} of {what}", 0) for k in ("x", "y", "width", "height", "rotation"))
                    kind, own, up = o["kind"], {}, 1
                    if o["gid"]:
                        tile_kind, own, _, _ = tile(whole(o["gid"], "gid", 1, (1 << 32) - 1))
                        kind, up = kind or tile_kind, -1        # A picture stands on its lower left corner.
                    angle = math.radians(turn)
                    a, b = w / 2, up * h / 2
                    place = x + a * math.cos(angle) - b * math.sin(angle) + x0, y + a * math.sin(angle) + b * math.cos(angle) + y0
                    own = {**common, **own, **o["props"]}
                    where = ground.spot(*place) if ground else (place[0] / unit[0], place[1] / unit[1])
                    size = ground.size(w, h) if ground else (w / unit[0], h / unit[1])
                    found.add(own.get("model") or kind or o["name"] or layer["name"] or "object", o["id"], *where, turn, list(size) if w and h else None, name=str(o["name"] or "")[:80], props=own)
            else:
                found.lose("picture layers")

    walk(layers, 0.0, 0.0, {})
    if str(head.get("infinite")) in ("1", "True", "true"):
        return None
    size = [whole(head.get(k), "The size of the map", 0, 1 << 20) for k in ("width", "height")]
    return ground.whole() if ground else size


# ---- LDtk ----------------------------------------------------------------------

def ldtk(raw, files, at, found, inside):
    root = read_json(raw, "The map")
    worlds = root.get("worlds") or []
    levels = list(root.get("levels") or []) + [level for w in worlds for level in w.get("levels") or []]
    check(levels, "This LDtk file has no levels.")
    names = [str(level.get("identifier")) for level in levels]
    if inside:
        check(inside in names, f"There is no level {inside}. This file has {', '.join(names[:12])}.")
        levels = [level for level, name in zip(levels, names) if name == inside]
    grid = max(number(root.get("defaultGridSize") or root.get("worldGridWidth"), "The grid", 16), 1)
    values = {}
    defs = root.get("defs") or {}
    for layer in defs.get("layers") or ():
        for v in layer.get("intGridValues") or ():
            values[layer.get("uid"), v.get("value")] = v.get("identifier") or f"{layer.get('identifier')} {v.get('value')}"
    tags = {(s.get("uid"), i): e.get("enumValueId") for s in defs.get("tilesets") or () for e in s.get("enumTags") or () for i in e.get("tileIds") or ()}
    sets = {s.get("uid"): s.get("identifier") for s in defs.get("tilesets") or ()}
    left, top, right, low = math.inf, math.inf, -math.inf, -math.inf
    for level in levels:
        wx, wy = (0.0, 0.0) if len(levels) == 1 else (number(level.get(k), "The place of a level", 0) for k in ("worldX", "worldY"))
        left, top = min(left, wx), min(top, wy)
        right, low = max(right, wx + number(level.get("pxWid"), "The width of a level", 0)), max(low, wy + number(level.get("pxHei"), "The height of a level", 0))
        layers = level.get("layerInstances")
        if layers is None and level.get("externalRelPath"):
            layers = read_json(beside(files, at, level["externalRelPath"]).read_bytes(), "A level file").get("layerInstances")
        for layer in layers or ():
            if layer.get("visible") is False:
                found.lose("hidden layers")
                continue
            name, size = str(layer.get("__identifier")), max(number(layer.get("__gridSize"), "The grid of a layer", grid), 1)
            x0, y0 = wx + number(layer.get("__pxTotalOffsetX"), "An offset", 0), wy + number(layer.get("__pxTotalOffsetY"), "An offset", 0)
            prefix = f"{level.get('identifier')} " if len(levels) > 1 else ""
            for e in layer.get("entityInstances") or ():
                px, pivot = e.get("px") or [0, 0], e.get("__pivot") or [0, 0]
                w, h = (number(e.get(k), "The size of an entity", 0) for k in ("width", "height"))
                props = {str(f.get("__identifier")): f.get("__value") for f in e.get("fieldInstances") or () if not isinstance(f.get("__value"), (dict, list)) and f.get("__value") is not None}
                x, y = (number(px[k], "The place of an entity") + (.5 - number(pivot[k], "A pivot")) * (w, h)[k] + (x0, y0)[k] for k in (0, 1))
                found.add(props.get("model") or e.get("__identifier") or "entity", str(e.get("iid") or f"{name} {x} {y}"), x / grid, y / grid, number(props.get("rotation"), "rotation", 0), [w / grid, h / grid], props=props)
            columns = max(int(number(layer.get("__cWid"), "The width of a layer", 1)), 1)
            cell = layer.get("intGridCsv") or []
            check(isinstance(cell, list) and len(cell) <= CELLS, "A layer is too large.")
            for n, v in enumerate(cell):
                if v:
                    kind = values.get((layer.get("layerDefUid"), v), f"{name} {v}")
                    found.add(kind, f"{prefix}{name} {n % columns}-{n // columns}", ((n % columns + .5) * size + x0) / grid, ((n // columns + .5) * size + y0) / grid, 0.0, [size / grid] * 2)
            # The tiles that LDtk draws by itself over an IntGrid are only its picture.
            for t in layer.get("gridTiles") or ():
                uid = layer.get("__tilesetDefUid")
                kind = tags.get((uid, t.get("t"))) or f"{sets.get(uid) or 'tile'} {t.get('t')}"
                x, y = (number((t.get("px") or [0, 0])[k], "The place of a tile") for k in (0, 1))
                found.add(kind, f"{prefix}{name} {x / size:g}-{y / size:g}", (x + size / 2 + x0) / grid, (y + size / 2 + y0) / grid, 0.0, [size / grid] * 2)
    for thing in found.things:
        thing["x"] -= left / grid
        thing["y"] -= top / grid
    return [(right - left) / grid, (low - top) / grid]


# ---- Tables --------------------------------------------------------------------

def read_json(raw, what):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as error:
        where = f" at line {error.lineno}" if isinstance(error, json.JSONDecodeError) else ""
        raise ValueError(f"{what} is cut off or no valid JSON{where}. Save it again.") from None


def rows_of(raw, form):
    if form == "json":
        doc = read_json(raw, "The table")
        while isinstance(doc, dict):
            inner = [v for v in doc.values() if isinstance(v, list) and v and all(isinstance(r, dict) for r in v)]
            check(len(inner) == 1 or not inner, "The JSON file holds several lists. Keep one list of rows, such as [{\"model\": \"oak\", \"x\": 4, \"z\": -2}].")
            if inner:
                doc = inner[0]
            elif doc and all(isinstance(v, dict) for v in doc.values()):
                doc = [{"name": k, **v} for k, v in doc.items()]
            else:
                doc = [doc]
        check(isinstance(doc, list) and doc and all(isinstance(r, dict) for r in doc), 'Expected a list of rows, such as [{"model": "oak", "x": 4, "z": -2}].')
        return [{str(k): (",".join(map(str, v)) if isinstance(v, list) else v) for k, v in r.items() if not isinstance(v, dict)} for r in doc]
    for code in ("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "cp1252"):
        try:
            text = raw.decode(code)
            break
        except UnicodeError:
            text = ""
    check(text.strip() and "\0" not in text, "The table is empty or not a text file.")
    first = text.lstrip("\r\n").partition("\n")[0]
    split = max(("\t", ";", ","), key=first.count)
    csv.field_size_limit(1 << 16)
    try:
        rows = list(csv.reader(io.StringIO(text.lstrip("\r\n")), delimiter=split))
    except csv.Error as error:
        raise ValueError(f"The table is damaged ({str(error)[:60]}). Save it again as CSV.") from None
    head = [h.strip() for h in rows[0]]
    check(len(set(filter(None, head))) == len(list(filter(None, head))), "Two columns have the same title. The first line must name the columns.")
    out = []
    for n, row in enumerate(rows[1:], 2):
        if not any(v.strip() for v in row):
            continue
        check(len(row) <= len(head) or not any(v.strip() for v in row[len(head):]), f"Line {n} has {len(row)} cells, and the first line names {len(head)} columns.")
        if split == ";":        # A comma as decimal point, as spreadsheets write it in half of Europe.
            row = [re.sub(r"^\s*(-?\d+),(\d+)\s*$", r"\1.\2", v) for v in row]
        out.append({h: v.strip() for h, v in zip(head, row) if h and v.strip()})
    return out


def table(raw, form, found):
    rows = rows_of(raw, form)
    check(len(rows) <= THINGS, f"The table has more than {THINGS} rows. Split it.")
    out = []
    for n, row in enumerate(rows, 1):
        low = {k.strip().lower(): k for k in row}
        kind = next((row[low[k]] for k in ("model", "kind", "class", "type", "slot") if k in low and row[low[k]] not in ("", None)), "")
        found.want(kind or "no model")
        out.append({"row": n, "kind": key_of(kind), "word": str(kind)[:80], **{k: row[low[k]] for k in ("x", "y", "z", "height", "yaw", "group", "id", "name") if k in low},
                    "props": {k.strip(): v for k, v in row.items() if k.strip().lower() not in PLACE and v is not None and v != ""}})
        turn = next((low[k] for k in ("rotation", "turn") if k in low), None)
        if turn and "yaw" not in low:
            out[-1]["yaw"] = -number(row[turn], f"{turn} in row {n}", 0)
    return out


def work(files, job):
    name, form = job["name"], job["form"]
    path = Path(files, name)
    check(path.stat().st_size <= LIMIT, "The file is larger than 64 MiB.")
    raw, at, found = path.read_bytes(), PurePosixPath(name).parent, Found(job["wanted"])
    said = {"ok": True}
    if form in ("csv", "tsv", "json"):
        said["rows"] = table(raw, form, found)
    else:
        try:
            said["size"] = ldtk(raw, Path(files), at, found, job.get("inside")) if form == "ldtk" else tiled(raw, form, Path(files), at, found)
        except (AttributeError, TypeError, IndexError, KeyError):
            raise ValueError("The map is damaged, or from a version that Parallax does not know. Save it again.") from None
    return {**said, "things": found.things, "kinds": [[found.words[k], n] for k, n in sorted(found.counts.items(), key=lambda row: -row[1])], "lost": found.lost}


def main(home, files):
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
        resource.setrlimit(resource.RLIMIT_CPU, (60, 60))
    except (ImportError, ValueError, OSError):
        pass
    try:
        said = work(files, json.loads(Path(home, "job.json").read_text()))
    except (ValueError, OSError, RecursionError) as error:
        said = {"ok": False, "reason": str(error)[:500]}
    except MemoryError:
        said = {"ok": False, "reason": "The file needs too much memory. Split it."}
    print(json.dumps(said))
    return 0 if said["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
