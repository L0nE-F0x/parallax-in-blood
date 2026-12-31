"""Small writers for the file formats that tools/intake.py reads. Only tests use them, so no model of anybody ships."""
from array import array
import base64
import struct
import subprocess
import zlib

if __package__:
    from . import pictures
else:
    import pictures

# A box of one metre with its corner at the origin: x to the right, y up, z to the viewer.
POINTS = [(x, y, z) for z in (0, 1) for y in (0, 1) for x in (0, 1)]
QUADS = [((4, 5, 7, 6), (0, 0, 1)), ((1, 0, 2, 3), (0, 0, -1)), ((5, 1, 3, 7), (1, 0, 0)), ((0, 4, 6, 2), (-1, 0, 0)), ((6, 7, 3, 2), (0, 1, 0)), ((0, 1, 5, 4), (0, -1, 0))]
CORNERS = [(0, 0), (1, 0), (1, 1), (0, 1)]


def z_up(v):
    return v[0], -v[2], v[1]


def pixels(wide=8, high=8, red=lambda x, y: 200, green=lambda x, y: x * 30, blue=lambda x, y: y * 30, alpha=lambda x, y: 255):
    return wide, high, [(red(x, y), green(x, y), blue(x, y), alpha(x, y)) for y in range(high) for x in range(wide)]


def png(picture=None, lanes=3):
    wide, high, rows = picture or pixels()
    return pictures.png(wide, high, lanes, b"".join(b"\0" + b"".join(bytes(p[:lanes]) for p in rows[y * wide:(y + 1) * wide]) for y in range(high)))


def tga(picture=None, packed=False, top=False):
    wide, high, rows = picture or pixels()
    lines = [rows[y * wide:(y + 1) * wide] for y in range(high)]
    body = b""
    for line in lines if top else lines[::-1]:
        for r, g, b, a in line:
            body += (b"\0" if packed else b"") + bytes((b, g, r, a))
    return struct.pack("<BBBHHBHHHHBB", 0, 0, 10 if packed else 2, 0, 0, 0, 0, 0, wide, high, 32, 8 | 32 * top) + body


def bmp(picture=None):
    wide, high, rows = picture or pixels()
    body = b"".join(b"".join(bytes((b, g, r)) for r, g, b, _ in rows[y * wide:(y + 1) * wide]) + b"\0" * (-3 * wide % 4) for y in range(high - 1, -1, -1))
    return struct.pack("<2sIHHIIiiHHIIiiII", b"BM", 54 + len(body), 0, 0, 54, 40, wide, high, 1, 24, 0, len(body), 0, 0, 0, 0) + body


def psd(picture=None):
    wide, high, rows = picture or pixels()
    return (struct.pack(">4sH6xHIIHH", b"8BPS", 1, 3, high, wide, 8, 3) + struct.pack(">IIIH", 0, 0, 0, 0)
            + b"".join(bytes(p[k] for p in rows) for k in range(3)))


def dds(picture=None, form="RGBA"):
    wide, high, rows = picture or pixels()
    flags, four, bits, masks = (0x41, b"\0" * 4, 32, (0xff, 0xff00, 0xff0000, 0xff000000)) if form == "RGBA" else (4, form.encode(), 0, (0, 0, 0, 0))
    head = struct.pack("<4sIIIIIII44xII4sIIIIIIIIII", b"DDS ", 124, 0x1007, high, wide, 0, 0, 0, 32, flags, four, bits, *masks, 0x1000, 0, 0, 0, 0)
    body = b""
    if form == "RGBA":
        body = b"".join(bytes(p) for p in rows)
    else:
        for y in range(0, high, 4):
            for x in range(0, wide, 4):
                r, g, b, a = rows[y * wide + x]
                one = struct.pack("<HHI", (r >> 3) << 11 | (g >> 2) << 5 | b >> 3, 0, 0)
                body += {"DXT1": one, "DXT5": bytes((a, 0)) + b"\0" * 6 + one, "ATI2": bytes((r, 0)) + b"\0" * 6 + bytes((g, 0)) + b"\0" * 6}[form]
    return head + body


def ktx2(picture=None, packed=False):
    wide, high, rows = picture or pixels()
    body = b"".join(bytes(p) for p in rows)
    data = zlib.compress(body) if packed else body
    return b"\xabKTX 20\xbb\r\n\x1a\n" + struct.pack("<9I4I2Q", 37, 1, wide, high, 0, 0, 1, 1, 3 if packed else 0, 0, 0, 0, 0, 0, 0) + struct.pack("<3Q", 104, len(data), len(body)) + data


def hdr(picture=None):
    wide, high, rows = picture or pixels()
    return b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y %d +X %d\n" % (high, wide) + b"".join(bytes((r, g, b, 128)) for r, g, b, _ in rows)


def exr(picture=None, packing=3):
    """Half floats, plain (0), RLE (1), ZIP by line (2) or by 16 lines (3)."""
    wide, high, rows = picture or pixels()

    def text(name, kind, data):
        return name.encode() + b"\0" + kind.encode() + b"\0" + struct.pack("<I", len(data)) + data
    channels = b"".join(c + b"\0" + struct.pack("<IIII", 1, 0, 1, 1) for c in (b"B", b"G", b"R")) + b"\0"
    box = struct.pack("<4i", 0, 0, wide - 1, high - 1)
    head = struct.pack("<II", 20000630, 2) + text("channels", "chlist", channels) + text("compression", "compression", bytes([packing])) + text("dataWindow", "box2i", box) + \
        text("displayWindow", "box2i", box) + text("lineOrder", "lineOrder", b"\0") + b"\0"
    step, parts = 16 if packing == 3 else 1, []
    for y in range(0, high, step):
        raw = b"".join(struct.pack(f"<{wide}e", *(p[k] / 255 for p in rows[line * wide:(line + 1) * wide])) for line in range(y, min(y + step, high)) for k in (2, 1, 0))
        out = raw
        if packing:
            mix = raw[0::2] + raw[1::2]
            mix = bytes([mix[0]] + [(b - a + 128) & 255 for a, b in zip(mix, mix[1:])])
            out = zlib.compress(mix) if packing > 1 else b"".join(bytes([256 - len(mix[i:i + 100])]) + mix[i:i + 100] for i in range(0, len(mix), 100))
            out = out if len(out) < len(raw) else raw
        parts.append(struct.pack("<iI", y, len(out)) + out)
    at, table = len(head) + 8 * len(parts), b""
    for part in parts:
        table += struct.pack("<Q", at)
        at += len(part)
    return head + table + b"".join(parts)


# A picture of 8 x 8, red above and blue below, written by ffmpeg.
WEBP = bytes.fromhex("5249464620000000574542505650384c130000002f07c001000f10f3bffff31f0ee63fa2fff10000")
JPEG = base64.b64decode(
    "/9j//gAQTGF2YzYzLjI0LjEwMAD/2wBDAAgEBAQEBAUFBQUFBQYGBgYGBgYGBgYGBgYHBwcICAgHBwcGBgcHCAgICAkJCQgICAgJCQoKCgwMCwsODg4RERT/xABUAAEBAAAAAAAAAAAA"
    "AAAAAAAFBwEBAQAAAAAAAAAAAAAAAAAABgcQAQADAQAAAAAAAAAAAAAAAAAWZOOjEQEAAwEAAAAAAAAAAAAAAAAAGGblpf/AABEIAAgACAMBEgACEgADEgD/2gAMAwEAAhEDEQA/AJpK"
    "qffEOVRktfH1FVNZDVnq5qav/9k=")


# ---- Models --------------------------------------------------------------------

def obj(mtl="box.mtl", more=""):
    out = ["# Made for a test", f"mtllib {mtl}" if mtl else ""]
    out += ["v %g %g %g" % p for p in POINTS] + ["vt %g %g" % c for c in CORNERS] + ["vn %g %g %g" % n for _, n in QUADS]
    for k, (ring, _) in enumerate(QUADS):
        if k in (0, 3):
            out.append("usemtl " + ("Wood" if k == 0 else "Red Paint"))
        out.append("f " + " ".join(f"{v + 1}/{c + 1}/{k + 1}" for c, v in enumerate(ring)))
    return ("\n".join(out) + "\n" + more).encode()


MTL = b"newmtl Wood\nKd 0.8 0.8 0.8\nNs 250\nmap_Kd -s 2 2 1 C:\\Art\\wood base.png\nmap_Bump -bm 1.0 wood_normal.png\n\nnewmtl Red Paint\nKd 1 0 0\nPr 0.25\nPm 1\n"


def corners_of(points=POINTS):
    for ring, normal in QUADS:
        for k in (0, 1, 2, 0, 2, 3):
            yield points[ring[k]], normal


def stl(text=False, colour=False):
    rows = [(tuple(z_up(p)), z_up(n)) for p, n in corners_of()]
    if text:
        return ("solid box\n" + "".join("facet normal %g %g %g\nouter loop\n" % rows[i][1] + "".join("vertex %g %g %g\n" % p for p, _ in rows[i:i + 3]) + "endloop\nendfacet\n"
                                          for i in range(0, 36, 3)) + "endsolid box\n").encode()
    return b"solid but binary".ljust(80, b" ") + struct.pack("<I", 12) + b"".join(
        struct.pack("<12fH", *rows[i][1], *rows[i][0], *rows[i + 1][0], *rows[i + 2][0], 0x8000 | (31 << 10 if i < 18 else 31) if colour else 0) for i in range(0, 36, 3))


def ply(form="ascii", colour=True):
    order = {"ascii": "", "binary_little_endian": "<", "binary_big_endian": ">"}[form]
    tint = "property uchar red\nproperty uchar green\nproperty uchar blue\n" if colour else ""
    head = f"ply\nformat {form} 1.0\ncomment test\nelement vertex 8\nproperty float x\nproperty float y\nproperty float z\n{tint}element face 6\nproperty list uchar int vertex_indices\nend_header\n"
    rows = [(*z_up(p), *((255, 0, 0) if p[1] else (0, 0, 255))) if colour else z_up(p) for p in POINTS]
    if form == "ascii":
        return (head + "".join(" ".join(f"{v:g}" for v in r) + "\n" for r in rows) + "".join(f"4 {' '.join(map(str, q))}\n" for q, _ in QUADS)).encode()
    return head.encode() + b"".join(struct.pack(order + ("3f3B" if colour else "3f"), *r) for r in rows) + b"".join(struct.pack(order + "B4i", 4, *q) for q, _ in QUADS)


# ---- FBX -----------------------------------------------------------------------

SECOND = 46186158000


class Node:
    def __init__(self, name, *values, kids=()):
        self.name, self.values, self.kids = name, values, list(kids)


class Letter(str):
    """One letter of an old FBX file, which text files write without quotes."""


def wide(value):
    if isinstance(value, Letter):
        return b"C" + value.encode()
    if isinstance(value, bool):
        return b"C" + bytes([value])
    if isinstance(value, int):
        return b"L" + struct.pack("<q", value) if abs(value) > 1 << 30 else b"I" + struct.pack("<i", value)
    if isinstance(value, float):
        return b"D" + struct.pack("<d", value)
    if isinstance(value, str):
        return b"S" + struct.pack("<I", len(value.encode())) + value.encode()
    if isinstance(value, bytes):
        return b"R" + struct.pack("<I", len(value)) + value
    raw = value.tobytes()
    packed = zlib.compress(raw) if len(raw) > 128 else raw
    return {"d": b"d", "f": b"f", "i": b"i", "q": b"l"}[value.typecode] + struct.pack("<III", len(value), len(raw) > 128, len(packed)) + packed


def fbx_binary(nodes, version=7400):
    big = version >= 7500
    end = b"\0" * (25 if big else 13)

    def write(node, at):
        body = b"".join(map(wide, node.values))
        name = node.name.encode()
        size = (25 if big else 13) + len(name) + len(body)
        kids = b""
        for kid in node.kids:
            kids += write(kid, at + size + len(kids))
        if node.kids:
            kids += end
        return struct.pack("<QQQB" if big else "<IIIB", at + size + len(kids), len(node.values), len(body), len(name)) + name + body + kids
    out = b"Kaydara FBX Binary  \0\x1a\0" + struct.pack("<I", version)
    for node in nodes:
        out += write(node, len(out))
    return out + end + b"\xfa\xbc\xab\x09" + b"\0" * 120


def fbx_text(nodes, version=7400):
    def write(node, deep):
        pad, out = "\t" * deep, []
        for v in node.values:
            if isinstance(v, array):
                body = ",".join(repr(x) if v.typecode in "fd" else str(x) for x in v)
                return f"{pad}{node.name}: *{len(v)} {{\n{pad}\ta: {body}\n{pad}}}\n"
            if isinstance(v, Letter):
                out.append(str(v))
                continue
            if isinstance(v, str) and "\0\1" in v:
                v = "::".join(v.split("\0\1")[::-1])
            out.append('"' + (v if isinstance(v, str) else "") + '"' if isinstance(v, (str, bytes)) else ("T" if v is True else "F") if isinstance(v, bool) else repr(v))
        return f"{pad}{node.name}: {', '.join(out)}" + (" {\n" + "".join(write(k, deep + 1) for k in node.kids) + pad + "}\n" if node.kids else "\n")
    return (f"; FBX {version / 1000:.1f}.0 project file\n; ----------------\n\n" + "".join(write(n, 0) for n in nodes)).encode()


def prop(name, *values):
    return Node("P", name, "", "", "A", *values)


def fbx(text=False, version=7400, picture=None, embedded=False, skinned=False, clips=(), mesh=True, unit=1.0, up=1, program="Test Maker"):
    """A box, or a box on two bones, with an optional picture and optional clips. Centimetres and Y up by default."""
    turn = z_up if up == 2 else (lambda v: v)
    points = array("d", [float(x) * 100 for p in POINTS for x in turn(p)])
    ring = array("i", [v if k < 3 else ~v for q, _ in QUADS for k, v in enumerate(q)])
    normals = array("d", [float(x) for _, n in QUADS for _ in range(4) for x in turn(n)])
    layer = [Node("LayerElementNormal", 0, kids=[Node("MappingInformationType", "ByPolygonVertex"), Node("ReferenceInformationType", "Direct"), Node("Normals", normals)]),
             Node("LayerElementUV", 0, kids=[Node("MappingInformationType", "ByPolygonVertex"), Node("ReferenceInformationType", "IndexToDirect"),
                                             Node("UV", array("d", [float(x) for c in CORNERS for x in c])), Node("UVIndex", array("i", [0, 1, 2, 3] * 6))]),
             Node("LayerElementMaterial", 0, kids=[Node("MappingInformationType", "ByPolygon"), Node("ReferenceInformationType", "IndexToDirect"),
                                                   Node("Materials", array("i", [0, 0, 0, 1, 1, 1]))])]
    objects, links = [], []
    if mesh:
        objects += [Node("Geometry", 100, "Box\0\1Geometry", "Mesh", kids=[Node("Vertices", points), Node("PolygonVertexIndex", ring), *layer]),
                    Node("Model", 200, "Box\0\1Model", "Mesh", kids=[Node("Version", 232), Node("Properties70", kids=[prop("Lcl Scaling", 1.0, 1.0, 1.0)])]),
                    Node("Material", 300, "Wood\0\1Material", "", kids=[Node("Properties70", kids=[prop("DiffuseColor", .5, .5, .5)])]),
                    Node("Material", 301, "Paint\0\1Material", "", kids=[Node("Properties70", kids=[prop("DiffuseColor", 1.0, 0.0, 0.0)])])]
        links += [("OO", 100, 200), ("OO", 200, 0), ("OO", 300, 200), ("OO", 301, 200)]
        if picture:
            objects += [Node("Texture", 400, "Map\0\1Texture", "", kids=[Node("FileName", "C:\\Art\\maps\\box_diffuse.png"), Node("RelativeFilename", "maps\\box_diffuse.png")]),
                        Node("Video", 401, "Clip\0\1Video", "Clip", kids=[Node("Filename", "C:\\Art\\maps\\box_diffuse.png"), *([Node("Content", picture)] if embedded else [])])]
            links += [("OP", 400, 300, "DiffuseColor"), ("OO", 401, 400)]
    if skinned or clips:
        for ident, name, above, t in ((500, "Hips", 0, (50.0, 0.0, 0.0)), (501, "Spine", 500, (0.0, 50.0, 0.0))):
            objects.append(Node("Model", ident, name + "\0\1Model", "LimbNode", kids=[Node("Properties70", kids=[prop("Lcl Translation", *turn(t)), prop("Lcl Rotation", 0.0, 0.0, 0.0)])]))
            links.append(("OO", ident, above))
    if skinned and mesh:
        objects.append(Node("Deformer", 600, "Skin\0\1Deformer", "Skin"))
        links.append(("OO", 600, 100))
        for ident, bone, at, members in ((601, 500, (50.0, 0.0, 0.0), [0, 1, 4, 5]), (602, 501, (50.0, 50.0, 0.0), [2, 3, 6, 7])):
            x, y, z = turn(at)
            objects.append(Node("Deformer", ident, "Cluster\0\1SubDeformer", "Cluster", kids=[
                Node("Indexes", array("i", members)), Node("Weights", array("d", [1.0] * 4)),
                Node("Transform", array("d", [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -x, -y, -z, 1])), Node("TransformLink", array("d", [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1]))]))
            links += [("OO", ident, 600), ("OO", bone, ident)]
    for k, name in enumerate(clips):
        base = 700 + 10 * k
        objects += [Node("AnimationStack", base, name + "\0\1AnimStack", ""), Node("AnimationLayer", base + 1, "BaseLayer\0\1AnimLayer", ""),
                    Node("AnimationCurveNode", base + 2, "R\0\1AnimCurveNode", "", kids=[Node("Properties70", kids=[prop("d|X", 0.0), prop("d|Y", 0.0), prop("d|Z", 0.0)])]),
                    Node("AnimationCurve", base + 3, "\0\1AnimCurve", "", kids=[
                        Node("KeyTime", array("q", [0, SECOND // 2, SECOND])), Node("KeyValueFloat", array("f", [0.0, 90.0, 0.0])),
                        Node("KeyAttrFlags", array("i", [4])), Node("KeyAttrDataFloat", array("f", [0.0] * 4)), Node("KeyAttrRefCount", array("i", [3]))])]
        links += [("OO", base + 1, base), ("OO", base + 2, base + 1), ("OP", base + 2, 501, "Lcl Rotation"), ("OP", base + 3, base + 2, "d|Z" if up == 1 else "d|Y")]
    axes = {1: (1, 1, 2, 1, 0, 1), 2: (2, 1, 1, -1, 0, 1)}[up]
    nodes = [Node("FBXHeaderExtension", kids=[Node("FBXHeaderVersion", 1003), Node("FBXVersion", version), Node("Creator", program)]),
             Node("GlobalSettings", kids=[Node("Version", 1000), Node("Properties70", kids=[prop(n, v) for n, v in zip(
                 ("UpAxis", "UpAxisSign", "FrontAxis", "FrontAxisSign", "CoordAxis", "CoordAxisSign"), axes)] + [prop("UnitScaleFactor", unit)])]),
             Node("Objects", kids=objects), Node("Connections", kids=[Node("C", *link) for link in links])]
    return fbx_text(nodes, version) if text else fbx_binary(nodes, version)


def fbx6(text=True, picture=False, skinned=False, clips=(), program="Test Maker", keys=None):
    """The same box as programs before 2011 wrote it: names for numbers, the mesh inside its Model and movements in Takes."""
    def old(name, *values):
        return Node("Property", name, "", "A", *values)

    def layer(name, how, near, *rows):
        return Node(name, 0, kids=[Node("Version", 101), Node("MappingInformationType", how), Node("ReferenceInformationType", near), *rows])
    model = Node("Model", "Box\0\1Model", "Mesh", kids=[
        Node("Version", 232), Node("Properties60", kids=[old("Lcl Translation", 0.0, 0.0, 0.0), old("Lcl Scaling", 1.0, 1.0, 1.0)]),
        Node("Vertices", *[float(x) * 100 for p in POINTS for x in p]), Node("PolygonVertexIndex", *[v if k < 3 else ~v for q, _ in QUADS for k, v in enumerate(q)]),
        layer("LayerElementNormal", "ByPolygonVertex", "Direct", Node("Normals", *[float(x) for _, n in QUADS for _ in range(4) for x in n])),
        layer("LayerElementUV", "ByPolygonVertex", "IndexToDirect", Node("UV", *[float(x) for c in CORNERS for x in c]), Node("UVIndex", *[0, 1, 2, 3] * 6)),
        layer("LayerElementMaterial", "ByPolygon", "IndexToDirect", Node("Materials", 0, 0, 0, 1, 1, 1)),
        layer("LayerElementTexture", "ByPolygon", "IndexToDirect", Node("TextureId", 0, 0, 0, -1, -1, -1))])
    objects = [model, Node("Material", "Wood\0\1Material", "", kids=[Node("Properties60", kids=[old("DiffuseColor", .5, .5, .5)])]),
               Node("Material", "Paint\0\1Material", "", kids=[Node("Properties60", kids=[old("DiffuseColor", 1.0, 0.0, 0.0)])])]
    links = [("OO", "Box\0\1Model", "Scene\0\1Model"), ("OO", "Wood\0\1Material", "Box\0\1Model"), ("OO", "Paint\0\1Material", "Box\0\1Model")]
    if picture:
        objects.append(Node("Texture", "Map\0\1Texture", "TextureVideoClip", kids=[Node("FileName", "C:\\Art\\box_diffuse.png"), Node("RelativeFilename", "maps\\box_diffuse.png")]))
        links.append(("OO", "Map\0\1Texture", "Box\0\1Model"))
    bones = (("Hips", "Scene", (50.0, 0.0, 0.0), (50.0, 0.0, 0.0), (0, 1, 4, 5)), ("Spine", "Hips", (0.0, 50.0, 0.0), (50.0, 50.0, 0.0), (2, 3, 6, 7)))
    if skinned:
        objects.append(Node("Deformer", "Skin Box\0\1Deformer", "Skin", kids=[Node("Version", 100)]))
        links.append(("OO", "Skin Box\0\1Deformer", "Box\0\1Model"))
    for name, above, place, (x, y, z), members in bones if skinned or clips else ():
        objects.append(Node("Model", name + "\0\1Model", "Limb", kids=[Node("Properties60", kids=[old("Lcl Translation", *place), old("Lcl Rotation", 0.0, 0.0, 0.0)])]))
        links.append(("OO", name + "\0\1Model", above + "\0\1Model"))
        if skinned:
            own = f"Cluster {name}\0\1SubDeformer"
            objects.append(Node("Deformer", own, "Cluster", kids=[
                Node("Indexes", *members), Node("Weights", 1.0, 1.0, 1.0, 1.0), Node("Transform", *map(float, (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -x, -y, -z, 1))),
                Node("TransformLink", *map(float, (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, y, z, 1)))]))
            links += [("OO", own, "Skin Box\0\1Deformer"), ("OO", name + "\0\1Model", own)]
    keys = keys or [0, 0.0, Letter("L"), SECOND // 2, 90.0, Letter("L"), SECOND, 0.0, Letter("L")]
    takes = [Node("Take", name, kids=[Node("Model", "Spine\0\1Model", kids=[Node("Channel", "Transform", kids=[Node("Channel", "R", kids=[
        Node("Channel", "Z", kids=[Node("Default", 0.0), Node("KeyVer", 4005), Node("KeyCount", 3), Node("Key", *keys), Node("Color", 1, 1, 1)])])])])]) for name in clips]
    nodes = [Node("FBXHeaderExtension", kids=[Node("FBXHeaderVersion", 1003), Node("FBXVersion", 6100), Node("Creator", "FBX SDK/FBX Plugins build 20070228")]),
             Node("Creator", program), Node("Objects", kids=objects), Node("Connections", kids=[Node("Connect", *link) for link in links]),
             Node("Takes", kids=[Node("Current", ""), *takes]),
             Node("Version5", kids=[Node("GlobalSettings", kids=[Node("Properties60", kids=[old("UpAxis", 1), old("UnitScaleFactor", 1.0)])])])]
    return fbx_text(nodes, 6100) if text else fbx_binary(nodes, 6100)


def dae(up="Y_UP", metre=".01", picture=None, skinned=False, clip="", faces="polylist", program="Test Maker", extra="", way="LINEAR"):
    """The box of the samples as COLLADA, in centimetres, with an optional picture, two bones and a clip that bends the upper one."""
    turn = z_up if up == "Z_UP" else (lambda v: v)
    line = lambda rows: " ".join(f"{float(x):g}" for row in rows for x in row)

    def source(name, wide_, rows, lanes=None):
        flat = [x for row in rows for x in row]
        return (f'<source id="{name}"><float_array id="{name}-array" count="{len(flat)}">{line(rows)}</float_array><technique_common>'
                f'<accessor source="#{name}-array" count="{len(flat) // wide_}" stride="{wide_}">' + "".join(f'<param name="{n}" type="float"/>' for n in (lanes or "XYZWPQ"[:wide_])) + "</accessor></technique_common></source>")
    parts = ""
    for n, (material, rings) in enumerate((("wood", QUADS[:3]), ("paint", QUADS[3:]))):
        rows = [[(v, n * 3 + k, c) for c, v in enumerate(ring)] for k, (ring, _) in enumerate(rings)]
        head = '<input semantic="VERTEX" source="#box-v" offset="0"/><input semantic="NORMAL" source="#box-n" offset="1"/><input semantic="TEXCOORD" source="#box-t" offset="2" set="0"/>'
        flat = lambda ring: " ".join(str(x) for corner in ring for x in corner)
        if faces == "polylist":
            body = f'<vcount>4 4 4</vcount><p>{" ".join(map(flat, rows))}</p>'
        elif faces == "polygons":
            body = "".join(f"<p>{flat(r)}</p>" for r in rows)
        elif faces == "triangles":
            body = "<p>" + " ".join(flat([r[a], r[b], r[c]]) for r in rows for a, b, c in ((0, 1, 2), (0, 2, 3))) + "</p>"
        elif faces == "trifans":
            body = "".join(f"<p>{flat(r)}</p>" for r in rows)
        else:
            body = "".join(f"<p>{flat([r[1], r[2], r[0], r[3]])}</p>" for r in rows)
        parts += f'<{faces} material="{material}-symbol" count="3">{head}{body}</{faces}>'
    bones = [("Hips", (50, 0, 0), (50, 0, 0)), ("Spine", (0, 50, 0), (50, 50, 0))]
    matrix = lambda v: f"1 0 0 {v[0]:g} 0 1 0 {v[1]:g} 0 0 1 {v[2]:g} 0 0 0 1"
    skin, hang = "", '<instance_geometry url="#box">%s</instance_geometry>'
    if skinned:
        skin = ('<library_controllers><controller id="box-skin"><skin source="#box"><bind_shape_matrix>1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1</bind_shape_matrix>'
                '<source id="s-j"><Name_array id="s-ja" count="2">Hips Spine</Name_array><technique_common><accessor source="#s-ja" count="2" stride="1"><param name="JOINT" type="name"/></accessor></technique_common></source>'
                '<source id="s-m"><float_array id="s-ma" count="32">' + " ".join(matrix([-x for x in turn(b[2])]) for b in bones) +
                '</float_array><technique_common><accessor source="#s-ma" count="2" stride="16"><param name="TRANSFORM" type="float4x4"/></accessor></technique_common></source>'
                + source("s-w", 1, [(1,)], ["WEIGHT"]) + '<joints><input semantic="JOINT" source="#s-j"/><input semantic="INV_BIND_MATRIX" source="#s-m"/></joints>'
                '<vertex_weights count="8"><input semantic="JOINT" source="#s-j" offset="0"/><input semantic="WEIGHT" source="#s-w" offset="1"/><vcount>1 1 1 1 1 1 1 1</vcount><v>0 0 0 0 1 0 1 0 0 0 0 0 1 0 1 0</v>'
                '</vertex_weights></skin></controller></library_controllers>')
        hang = '<instance_controller url="#box-skin"><skeleton>#n-Hips</skeleton>%s</instance_controller>'
    binds = "<bind_material><technique_common>" + "".join(f'<instance_material symbol="{m}-symbol" target="#{m}"><bind_vertex_input semantic="UVMap" input_semantic="TEXCOORD" input_set="0"/></instance_material>'
                                                          for m in ("wood", "paint")) + "</technique_common></bind_material>"
    axis = "0 0 1" if up == "Y_UP" else "0 1 0"
    tree = ("".join(f'<node id="n-{n}" sid="{n}" name="{n}" type="JOINT"><translate sid="t">{line([turn(t)])}</translate><rotate sid="bend">{axis} 0</rotate>' for n, t, _ in bones) + "</node></node>") if skinned or clip else ""
    moves = ""
    if clip:
        names = f'<source id="a-i"><Name_array id="a-ia" count="3">{way} {way} {way}</Name_array><technique_common><accessor source="#a-ia" count="3" stride="1"><param name="INTERPOLATION" type="name"/></accessor></technique_common></source>'
        moves = ('<library_animations><animation id="a">' + source("a-t", 1, [(0,), (.5,), (1,)], ["TIME"]) + source("a-v", 1, [(0,), (90,), (0,)], ["ANGLE"]) + names +
                 '<sampler id="a-s"><input semantic="INPUT" source="#a-t"/><input semantic="OUTPUT" source="#a-v"/><input semantic="INTERPOLATION" source="#a-i"/></sampler>'
                 '<channel source="#a-s" target="n-Spine/bend.ANGLE"/></animation></library_animations>'
                 f'<library_animation_clips><animation_clip id="c" name="{clip}" start="0" end="1"><instance_animation url="#a"/></animation_clip></library_animation_clips>')
    image = '<library_images><image id="map"><init_from>file:///C:/Art/wood%20base.png</init_from></image></library_images>' if picture else ""
    params = '<newparam sid="face"><surface type="2D"><init_from>map</init_from></surface></newparam><newparam sid="look"><sampler2D><source>face</source></sampler2D></newparam>' if picture else ""
    wood = '<texture texture="look" texcoord="UVMap"/>' if picture else "<color>.5 .5 .5 1</color>"
    return (f'<?xml version="1.0" encoding="utf-8"?>\n<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1"><asset><contributor><authoring_tool>{program}</authoring_tool></contributor>'
            f'<unit name="unit" meter="{metre}"/><up_axis>{up}</up_axis></asset>{extra}{image}<library_effects><effect id="wood-fx"><profile_COMMON>{params}<technique sid="c"><lambert><diffuse>{wood}</diffuse></lambert></technique></profile_COMMON></effect>'
            '<effect id="paint-fx"><profile_COMMON><technique sid="c"><phong><diffuse><color>1 0 0 1</color></diffuse></phong></technique></profile_COMMON></effect></library_effects>'
            '<library_materials><material id="wood" name="Wood"><instance_effect url="#wood-fx"/></material><material id="paint" name="Paint"><instance_effect url="#paint-fx"/></material></library_materials>'
            '<library_geometries><geometry id="box" name="Box"><mesh>' + source("box-p", 3, [[x * 100 for x in turn(p)] for p in POINTS]) + source("box-n", 3, [turn(n) for _, n in QUADS]) + source("box-t", 2, CORNERS, "ST") +
            f'<vertices id="box-v"><input semantic="POSITION" source="#box-p"/></vertices>{parts}</mesh></geometry></library_geometries>{skin}{moves}'
            f'<library_visual_scenes><visual_scene id="scene">{tree}<node id="n-box" name="Box"><matrix sid="m">1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1</matrix>{hang % binds}</node></visual_scene></library_visual_scenes>'
            '<scene><instance_visual_scene url="#scene"/></scene></COLLADA>').encode()


def bvh(names=("Hips", "Spine"), size=1.0, frames=121, pace=1 / 120, order="Zrotation Xrotation Yrotation"):
    """Two joints, the upper bends by 90 degrees and back in one second."""
    rows = [f"0 {90 * size:g} 0 0 0 0 {90 - abs(k / (frames - 1) * 180 - 90):.6f} 0 0" for k in range(frames)]
    return (f"HIERARCHY\nROOT {names[0]}\n{{\n OFFSET 0 0 0\n CHANNELS 6 Xposition Yposition Zposition {order}\n JOINT {names[1]}\n {{\n  OFFSET 0 {85 * size:g} 0\n  CHANNELS 3 {order}\n"
            f"  End Site\n  {{\n   OFFSET 0 {85 * size:g} 0\n  }}\n }}\n}}\nMOTION\nFrames: {frames}\nFrame Time: {pace:.8f}\n" + "\n".join(rows) + "\n").encode()


def threemf(resources, build, unit="centimeter", files=None, words="", spaces=""):
    """A 3MF archive around the given objects."""
    import io
    import zipfile
    out = io.BytesIO()
    head = f'<?xml version="1.0"?>\n<model unit="{unit}" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02" xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06"{spaces}>'
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/own.model" Id="r" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/own.model", f"{head}{words}<resources>{resources}</resources><build>{build}</build></model>")
        for name, body in (files or {}).items():
            z.writestr(name, body if isinstance(body, bytes) else f"{head}<resources>{body}</resources><build/></model>")
    return out.getvalue()


def printed(ident=1, faces="", more="", turn=z_up, size=100):
    """The box as an object of 3MF. `faces` gives the properties of all triangles, or a list with those of each side."""
    points = "".join('<vertex x="%g" y="%g" z="%g"/>' % tuple(x * size for x in turn(p)) for p in POINTS)
    rows = ""
    for n, (ring, _) in enumerate(QUADS):
        own = faces if isinstance(faces, str) else faces[n]
        rows += "".join('<triangle v1="%d" v2="%d" v3="%d" %s/>' % (*(ring[k] for k in three), own) for three in ((0, 1, 2), (0, 2, 3)))
    return f'<object id="{ident}" type="model" {more}><mesh><vertices>{points}</vertices><triangles>{rows}</triangles></mesh></object>'


def vrm(raw, version="1.0"):
    """A GLB with the joints Hips and Spine as a person of VRM 1 or 0."""
    if __package__:
        from . import adopt_glb
    else:
        import adopt_glb
    glb = adopt_glb.Glb(raw)
    nodes = glb.list("nodes")
    at = {n["name"]: k for k, n in enumerate(nodes) if n.get("name") in ("Hips", "Spine")}
    nodes[at["Hips"]]["name"], nodes[at["Spine"]]["name"] = "J_Bip_C_Hips", "J_Bip_C_Spine"
    if version == "1.0":
        meta = {"name": "Mira", "authors": ["Ada", "Ben"], "licenseUrl": "https://vrm.dev/licenses/1.0/", "commercialUsage": "personalNonProfit", "allowRedistribution": False}
        glb.doc["extensions"] = {"VRMC_vrm": {"specVersion": "1.0", "meta": meta, "humanoid": {"humanBones": {"hips": {"node": at["Hips"]}, "spine": {"node": at["Spine"]}}},
                                              "expressions": {"preset": {"happy": {}, "aa": {}}, "custom": {"Wink": {}}}},
                                 "VRMC_springBone": {"springs": [{}, {}]}}
    else:
        meta = {"title": "Mira", "author": "Ada", "licenseName": "CC_BY_NC", "commercialUssageName": "Disallow"}
        glb.doc["extensions"] = {"VRM": {"meta": meta, "humanoid": {"humanBones": [{"bone": "hips", "node": at["Hips"]}, {"bone": "spine", "node": at["Spine"]}]},
                                         "blendShapeMaster": {"blendShapeGroups": [{"name": "Joy"}]}, "secondaryAnimation": {"boneGroups": [{}]}}}
    return glb.pack()


CHARACTERS = [*range(32, 127), *range(160, 256)]


def font(otf=False, names=None, characters=CHARACTERS, embed=0, woff=False, wide=600):
    """A font whose letters are blocks: a capital is 700 units high, a small letter 500, with a round hole or a notch."""
    import struct
    glyphs = [b""]
    high = [700 if c < 97 or c in range(192, 224) else 500 for c in characters]
    for c, tall in zip(characters, high):
        if c in (32, 160):
            glyphs.append(b"\x0e" if otf else b"")
        elif otf:
            def n(v):
                return struct.pack(">Bh", 28, v)
            # A block, and a hole made of four curves through a local subroutine.
            glyphs.append(n(50) + n(0) + b"\x15" + n(tall) + n(400) + n(-tall) + b"\x07" + n(-200) + n(150) + b"\x15" + n(-107) + b"\x0a" + b"\x0e")
        else:
            flags = [1, 1, 1, 1] + [1, 0, 0, 0, 0]
            points = [(50, 0), (50, tall), (450, tall), (450, 0), (250, 150), (400, 150), (400, 300), (100, 300), (100, 150)]
            dx = [b[0] - a[0] for a, b in zip([(0, 0)] + points, points)]
            dy = [b[1] - a[1] for a, b in zip([(0, 0)] + points, points)]
            raw = struct.pack(">5h", 2, 50, 0, 450, tall) + struct.pack(">2HH", 3, 8, 0) + bytes(flags) + struct.pack(">9h", *dx) + struct.pack(">9h", *dy)
            glyphs.append(raw + b"\0" * (len(raw) % 2))
    if not otf and 0xc4 in characters:      # A letter made of another one, half as large and moved.
        glyphs[1 + characters.index(0xc4)] = struct.pack(">5h", -1, 0, 0, 400, 400) + struct.pack(">HHhhh", 0x0001 | 0x0002 | 0x0008, 1 + characters.index(65), 100, 40, 8192)
    count = len(glyphs)
    segments = [(a, b) for a, b in ((32, 126), (160, 255)) if a in characters and b in characters] or [(c, c) for c in characters]
    segments.append((0xffff, 0xffff))
    deltas = [(1 + characters.index(a) - a) & 0xffff if a != 0xffff else 1 for a, _ in segments]
    n = len(segments)
    cmap = struct.pack(">HHHHI", 0, 1, 3, 1, 12) + struct.pack(">7H", 4, 16 + 8 * n, 0, 2 * n, 0, 0, 0) + struct.pack(f">{n}H", *(b for _, b in segments)) + b"\0\0" + \
        struct.pack(f">{n}H", *(a for a, _ in segments)) + struct.pack(f">{n}H", *deltas) + b"\0\0" * n
    texts = {1: "Block Test", 2: "Regular", 4: "Block Test Regular", 0: "Copyright 2026 The Block Authors", 13: "Free under the SIL Open Font License 1.1", 14: "https://openfontlicense.org",
             **(names or {})}
    rows, blob = b"", b""
    for key, text in sorted(texts.items()):
        data = text.encode("utf-16-be")
        rows += struct.pack(">6H", 3, 1, 0x409, key, len(data), len(blob))
        blob += data
    tables = {"cmap": cmap, "head": struct.pack(">IIIIHHQQ4hHHhhh", 0x10000, 0, 0, 0x5f0f3cf5, 0, 1000, 0, 0, 0, 0, 450, 700, 0, 8, 2, 1, 0),
              "hhea": struct.pack(">I3hH11hH", 0x10000, 800, -200, 0, wide, *[0] * 11, count), "hmtx": struct.pack(">Hh", wide, 50) * count,
              "maxp": struct.pack(">IH", 0x5000 if otf else 0x10000, count) + (b"" if otf else b"\0" * 26),
              "name": struct.pack(">HHH", 0, len(texts), 6 + 12 * len(texts)) + rows + blob, "OS/2": struct.pack(">HhHHH", 3, wide, 400, 5, embed) + b"\0" * 86}
    if otf:
        def index(items):
            ends = [1]
            for item in items:
                ends.append(ends[-1] + len(item))
            return struct.pack(">HB", len(items), 4) + b"".join(struct.pack(">I", e) for e in ends) + b"".join(items)

        def number(v):
            return struct.pack(">Bi", 29, v)

        c = 83      # A quarter of a circle of 150 units.
        hole = b"".join(struct.pack(">Bh", 28, v) for v in (c, 0, 67, 67, 0, c, 0, c, -67, 67, -c, 0, -c, 0, -67, -67, 0, -c, 0, -c, 67, -67, c, 0)) + b"\x08\x0b"
        start = bytes([1, 0, 4, 4]) + index([b"Block"])
        private = number(6) + b"\x13"       # The subroutines follow at once.

        def top(chars, at):
            return index([number(chars) + b"\x11" + number(len(private)) + number(at) + b"\x12"])

        base = len(start) + len(top(0, 0)) + 4
        letters = index([b"\x0e", *glyphs[1:]])
        tables["CFF "] = start + top(base, base + len(letters)) + b"\0" * 4 + letters + private + index([hole])
    else:
        loca, at = [0], 0
        for g in glyphs:
            at += len(g)
            loca.append(at)
        tables |= {"glyf": b"".join(glyphs), "loca": struct.pack(f">{len(loca)}I", *loca)}
    rows, blob, at = b"", b"", (44 + 20 * len(tables)) if woff else 12 + 16 * len(tables)
    for tag, data in sorted(tables.items()):
        packed = zlib.compress(data) if woff else data
        packed = packed if len(packed) < len(data) else data
        rows += tag.encode() + (struct.pack(">IIII", at + len(blob), len(packed), len(data), 0) if woff else struct.pack(">III", 0, at + len(blob), len(data)))
        blob += packed + b"\0" * (-len(packed) % 4)
    flavour = b"OTTO" if otf else b"\0\1\0\0"
    if woff:
        return b"wOFF" + flavour + struct.pack(">IHHIHHIIIII", at + len(blob), len(tables), 0, 0, 1, 0, 0, 0, 0, 0, 0) + rows + blob
    return flavour + struct.pack(">HHHH", len(tables), 0, 0, 0) + rows + blob


def unpacked_brotli(data):
    """Brotli that stores its bytes as they are."""
    out = b""
    for at in range(0, len(data), 65536):
        part = data[at:at + 65536]
        bits = (len(part) - 1) << 3 | 1 << 19       # Not the last, four digits for the size, stored.
        out += (bits << 1 if not at else bits).to_bytes(3, "little") + part
    return out + b"\3"


def woff2(raw, short=True):
    """The TTF or OTF as WOFF2. `short` writes the outlines and the widths in the way that this format has for them."""
    if __package__:
        from . import intake_font
    else:
        import intake_font
    font, tags = intake_font.Font(raw), intake_font.TAGS
    tables = {tag: bytes(data) for tag, data in font.tables.items()}

    def number(v):
        out = bytes([v & 127])
        while v := v >> 7:
            out = bytes([v & 127 | 128]) + out
        return out

    def little(v):
        return b"\xfd" + struct.pack(">H", v)
    brief = {}
    if short and "glyf" in tables:
        ends = struct.unpack(f">{len(tables['loca']) // 4}I", tables["loca"])
        counts, points, flags, shapes, parts, boxes, chosen = b"", b"", b"", b"", b"", b"", bytearray((len(ends) + 30 >> 5) << 2)
        for k, (a, b) in enumerate(zip(ends, ends[1:])):
            one = tables["glyf"][a:b]
            rings = struct.unpack_from(">h", one)[0] if one else 0
            counts += struct.pack(">h", rings)
            if rings < 0:
                parts += one[10:]
            if rings < 0 or k % 5 == 1:         # The others leave their box to the reader.
                if one:
                    chosen[k >> 3] |= 128 >> (k & 7)
                    boxes += one[2:10]
            if rings > 0:
                last = struct.unpack_from(f">{rings}H", one, 10)
                points += b"".join(little(e - d) for d, e in zip((-1, *last), last))
                at, many = 12 + 2 * rings, last[-1] + 1
                steps = struct.unpack_from(f">{2 * many}h", one, at + many)
                for n in range(many):
                    dx, dy = steps[n], steps[many + n]
                    flags += bytes([(0 if one[at + n] & 1 else 128) | 124 + (dx > 0) + 2 * (dy > 0)])
                    shapes += struct.pack(">HH", abs(dx), abs(dy))
                shapes += little(0)
        streams = [counts, points, flags, shapes, parts, bytes(chosen) + boxes, b""]
        brief["glyf"] = struct.pack(">HHHH7I", 0, 0, len(ends) - 1, 1, *map(len, streams)) + b"".join(streams)
        brief["loca"] = b""
        many = struct.unpack_from(">H", tables["hhea"], 34)[0]
        brief["hmtx"] = b"\3" + b"".join(tables["hmtx"][4 * k:4 * k + 2] for k in range(many))
    rows = body = b""
    for tag in sorted(tables, key=lambda t: (t == "loca", t)) if not brief else [*sorted(tables.keys() - {"glyf", "loca"}), "glyf", "loca"]:
        way = 0 if tag in brief or tag not in ("glyf", "loca") else 3
        way = 1 if tag == "hmtx" and tag in brief else way
        data = brief.get(tag, tables[tag])
        rows += bytes([way << 6 | (tags.index(tag) if tag in tags else 63)]) + (b"" if tag in tags else tag.encode()) + number(len(tables[tag])) + (number(len(data)) if tag in brief else b"")
        body += data
    packed = unpacked_brotli(body)
    return struct.pack(">4s4sIHHIIHHIIIII", b"wOF2", raw[:4], 48 + len(rows) + len(packed), len(tables), 0, len(raw), len(packed), 1, 0, 0, 0, 0, 0, 0) + rows + packed


TILESET = b"""<?xml version="1.0" encoding="UTF-8"?>
<tileset version="1.10" name="Town" tilewidth="16" tileheight="16" tilecount="4" columns="2">
 <image source="town.png" width="32" height="32"/>
 <tile id="1" class="wall"><properties><property name="role" value="wall"/><property name="flags" value="solid"/></properties></tile>
 <tile id="2" type="tree"/>
</tileset>
"""


def tmx(packing="csv", x=48, extra="", tiles=None):
    """A map of 6 by 4 tiles with an outside tileset: grass, two walls, a tree, and objects with values."""
    import gzip
    rows = tiles or [1, 1, 1, 1, 1, 1, 1, 2, 2, 1, 1, 1, 1, 1, 1, 1, 0x80000000 | 0x20000000 | 3, 1, 0, 0, 0, 0, 0, 0]
    raw = struct.pack("<24I", *rows)
    data = {"csv": lambda: '<data encoding="csv">\n' + ",".join(map(str, rows)) + "\n</data>",
            "zlib": lambda: '<data encoding="base64" compression="zlib">\n   ' + base64.b64encode(zlib.compress(raw)).decode() + "\n  </data>",
            "gzip": lambda: '<data encoding="base64" compression="gzip">' + base64.b64encode(gzip.compress(raw)).decode() + "</data>",
            "xml": lambda: "<data>" + "".join(f'<tile gid="{g}"/>' for g in rows) + "</data>"}[packing]()
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<map version="1.10" tiledversion="1.11.0" orientation="orthogonal" width="6" height="4" tilewidth="16" tileheight="16" infinite="0">
 <tileset firstgid="1" source="Town.tsx"/>
 <layer id="1" name="Ground" width="6" height="4">{data}</layer>
 <objectgroup id="2" name="Things">
  <object id="4" name="Red gem" type="gem" x="{x}" y="16" width="16" height="16"><properties><property name="role" value="pickup"/><property name="value" type="int" value="25"/><property name="secret" value="yes"/></properties></object>
  <object id="5" type="gem" x="0" y="0" rotation="90"><point/></object>
  <object id="6" name="Border"><polygon points="0,0 10,0 10,10"/></object>
  {extra}
 </objectgroup>
</map>
""".encode()


def tmj(**more):
    """The same as JSON, with the tileset inside and tiles in chunks."""
    import json
    walls = {"id": 1, "class": "wall", "properties": [{"name": "role", "type": "string", "value": "wall"}]}
    return json.dumps({"type": "map", "tiledversion": "1.11.0", "orientation": "orthogonal", "infinite": True, "width": 6, "height": 4, "tilewidth": 16, "tileheight": 16, "layers": [
        {"type": "tilelayer", "name": "Ground", "chunks": [{"x": -2, "y": 0, "width": 2, "height": 2, "data": [2, 0, 0, 2]}, {"x": 0, "y": 0, "width": 2, "height": 1, "data": [2, 1]}]},
        {"type": "group", "name": "All", "offsetx": 16, "layers": [{"type": "objectgroup", "name": "Things", "objects": [
            {"id": 9, "name": "", "type": "gem", "x": 0, "y": 16, "width": 16, "height": 16, "gid": 3, "rotation": 0, "properties": []}]}]}],
        "tilesets": [{"firstgid": 1, "name": "Town", "tilewidth": 16, "tileheight": 16, "tiles": [walls, {"id": 2, "type": "tree"}]}], **more}).encode()


def ldtk(levels=1):
    import json
    entity = {"__identifier": "Gem", "iid": "a1b2c3d4-0000-11ee-9999-aaaaaaaaaaaa", "px": [24, 40], "width": 16, "height": 16, "__pivot": [0.5, 1],
              "fieldInstances": [{"__identifier": "value", "__type": "Int", "__value": 40}, {"__identifier": "role", "__type": "String", "__value": "pickup"}]}
    rows = [{"identifier": f"Level_{n}", "worldX": 64 * n, "worldY": 0, "pxWid": 64, "pxHei": 48, "layerInstances": [
        {"__identifier": "Entities", "__type": "Entities", "__gridSize": 16, "__cWid": 4, "__cHei": 3, "entityInstances": [{**entity, "iid": f"{n}{entity['iid']}"}]},
        {"__identifier": "Blocks", "__type": "IntGrid", "__gridSize": 16, "__cWid": 4, "__cHei": 3, "layerDefUid": 7, "intGridCsv": [1, 1, 1, 1] + [0] * 8, "autoLayerTiles": [{"px": [0, 0], "t": 3}]}]}
        for n in range(levels)]
    return json.dumps({"__header__": {"app": "LDtk", "appVersion": "1.5.3"}, "defaultGridSize": 16, "defs": {"layers": [{"identifier": "Blocks", "uid": 7, "intGridValues": [
        {"value": 1, "identifier": "wall"}]}], "tilesets": []}, "levels": rows}).encode()


def blender_files(folder):
    """Generate a cube and a moving, textured rig. Both contain a disabled-on-import startup text."""
    code = """
import bpy, sys
from pathlib import Path
folder = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 0.5))
box = bpy.context.object
t = bpy.data.texts.new("start.py")
t.write("import bpy, pathlib; pathlib.Path('/work/ran').write_text('x'); bpy.ops.mesh.primitive_cube_add(size=9)")
t.use_module = True
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "cube.blend"), compress=True)
mat = bpy.data.materials.new("Sky")
mat.use_nodes = True
box.data.materials.append(mat)
nodes = mat.node_tree.nodes
tex = nodes.new("ShaderNodeTexImage")
tex.image = bpy.data.images.new("Squares", width=4, height=4)
tex.image.pixels[:] = [c for i in range(16) for c in (0.1, 0.8 if i % 2 else 0.3, 1, 1)]
tex.image.pack()
mat.node_tree.links.new(tex.outputs['Color'], nodes.get("Principled BSDF").inputs["Base Color"])
bpy.ops.object.armature_add()
rig = bpy.context.object
box.parent = rig
bone = rig.pose.bones[0]
box.vertex_groups.new(name=bone.name).add(list(range(len(box.data.vertices))), 1, 'REPLACE')
box.modifiers.new(type='ARMATURE',name="Swing").object = rig
bone.rotation_mode = 'XYZ'
for frame, angle in [(1, 0), (13, 0.5), (25, 0)]:
    bone.rotation_euler = (angle, 0, 0)
    bone.keyframe_insert(data_path="rotation_euler", frame=frame)
rig.animation_data.action.name="Idle"
bpy.context.scene.frame_end = 25
bpy.context.scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(folder / "swing.blend"), compress=True)
"""
    subprocess.run(["blender", "-b", "--factory-startup", "--disable-autoexec", "--offline-mode", "-t", "2",
                    "--python-exit-code", "1", "--python-expr", code, "--", folder], check=True, capture_output=True, timeout=60)


def ase(depth=32, frames=3, wide=12, high=10, hidden=True, tags=(("idle", 0, 0, 0), ("walk", 1, 2, 2)), extra=()):
    """An Aseprite file: a ground layer, a dot that moves two pixels in each frame at half strength, a hidden layer and tags.

    The outermost pixels are empty in all frames. `extra` has (layer chunk, cel chunk) as bytes for frame 0.
    """
    import struct
    import zlib
    colours = [(0, 0, 0, 0), (200, 40, 40, 255), (40, 200, 40, 255), (40, 40, 200, 255)]

    def packed(indices):
        if depth == 8:
            raw = bytes(indices)
        elif depth == 16:
            raw = b"".join(bytes((colours[i][0], colours[i][3])) for i in indices)
        else:
            raw = b"".join(bytes(colours[i]) for i in indices)
        return zlib.compress(raw)

    def text(value):
        return struct.pack("<H", len(value.encode())) + value.encode()

    def chunk(kind, body):
        return struct.pack("<IH", len(body) + 6, kind) + body

    def layer(name, seen=1, strength=255, mode=0, sort=0, level=0):
        return chunk(0x2004, struct.pack("<HHHHHHB3x", seen, sort, level, 0, 0, mode, strength) + text(name))

    def cel(index, x, y, w, h, indices, strength=255):
        return chunk(0x2005, struct.pack("<HhhBHh5xHH", index, x, y, strength, 2, 0, w, h) + packed(indices))
    parts = []
    for n in range(frames):
        rows = []
        if n == 0:
            rows.append(chunk(0x2019, struct.pack("<III8x", 4, 0, 3) + b"".join(struct.pack("<H4B", 0, *c) for c in colours)))
            rows += [layer("Ground"), layer("Dot", strength=128), layer("Notes", seen=0)]
            rows += [first for first, _ in extra]
            rows.append(cel(0, 1, 6, 10, 3, [1] * 30))
            if hidden:
                rows.append(cel(2, 0, 0, wide, high, [3] * (wide * high)))
            rows += [second for _, second in extra]
            if tags:
                rows.append(chunk(0x2018, struct.pack("<H8x", len(tags)) + b"".join(struct.pack("<HHBH6x4x", a, b, way, 0) + text(name) for name, a, b, way in tags)))
        else:
            rows.append(chunk(0x2005, struct.pack("<HhhBHh5xH", 0, 1, 6, 255, 1, 0, 0)))      # the same ground
        rows.append(cel(1, 2 + 2 * n, 1, 2, 7, [2] * 14))
        body = b"".join(rows)
        parts.append(struct.pack("<IHHH2xI", len(body) + 16, 0xF1FA, len(rows), 100 + 50 * n, len(rows)) + body)
    body = b"".join(parts)
    head = struct.pack("<IHHHHHIHIIB3xHBB", 128 + len(body), 0xA5E0, frames, wide, high, depth, 1, 100, 0, 0, 0, 4, 1, 1)
    return head + bytes(128 - len(head)) + body
