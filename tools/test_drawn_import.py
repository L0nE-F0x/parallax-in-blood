"""Sprites with frames and SVG drawings: which pixels, layers and times come in, and that a changed source keeps the game."""
import hashlib
import json
import random
import struct
import subprocess
import time
import unittest
import unittest.mock
import zlib

import adopt_glb
import intake_bc7
import intake_samples as samples
import intake_sprite
import intake_svg
import origins
import pictures
from test_intake import Case, ROOT
from test_game_mcp import GameCase

GROUND, DOT, MIXED = (200, 40, 40, 255), (40, 200, 40, 128), (120, 120, 40, 255)


def chunk(kind, body):
    return struct.pack("<IH", len(body) + 6, kind) + body


class Sprites(Case):
    def shown(self, clip, when):
        """The frames of the board that are seen at a time of a clip."""
        rows = next(a for a in self.glb.list("animations") if a["name"] == clip)
        out = []
        for channel in rows["channels"]:
            own = rows["samplers"][channel["sampler"]]
            times, sizes = (self.glb.values(own[k])[0] for k in ("input", "output"))
            self.assertEqual(own["interpolation"], "STEP")
            if sizes[3 * max(k for k, t in enumerate(times) if t <= when + 1e-6 or k == 0)]:
                out.append(self.glb.list("nodes")[channel["target"]["node"]]["name"])
        return out

    def length(self, clip):
        rows = next(a for a in self.glb.list("animations") if a["name"] == clip)
        return round(max(self.glb.values(s["input"])[0][-1] for s in rows["samplers"]), 4)

    def test_layers_strengths_and_times_of_all_colour_modes(self):
        for depth, (ground, dot, mixed) in {32: (GROUND, DOT, MIXED), 8: (GROUND, DOT, MIXED), 16: ((200, 200, 200, 255), (40, 40, 40, 128), (120, 120, 120, 255))}.items():
            with self.subTest(depth):
                one = intake_sprite.read_ase(samples.ase(depth))
                self.assertEqual((one.wide, one.high, one.times), (12, 10, [.1, .15, .2]))
                self.assertEqual(one.layers, [("Ground", True), ("Dot", True), ("Notes", False)])
                for n, frame in enumerate(one.frames):
                    at = [tuple(frame[(y * 12 + x) * 4:(y * 12 + x) * 4 + 4]) for x, y in ((2 + 2 * n, 2), (2 + 2 * n, 6), (9, 8), (0, 0))]
                    self.assertEqual(at, [dot, mixed, ground, (0, 0, 0, 0)], "The ground of the later frames is linked, and the hidden layer stays away")

    def test_a_tag_is_a_clip_and_one_whole_frame_is_always_seen(self):
        out = self.open("Hero.aseprite", samples.ase(tags=(("idle", 0, 0, 0), ("walk", 1, 2, 0), ("sway", 0, 2, 2), ("back", 0, 2, 1))))
        self.assertEqual(self.note["opened"]["clips"], ["idle", "walk", "sway", "back"])
        self.assertEqual((self.note["opened"]["size_m"], self.note["opened"]["layers"]), ([1.25, 1, 0], ["Ground", "Dot"]))
        self.assertIn("Hidden layers: Notes.", self.note["left_out"])
        self.assertEqual([self.length(c) for c in ("idle", "walk", "sway", "back")], [.1, .35, .6, .45])
        self.assertEqual([self.shown("back", t) for t in (0, .1, .19, .21, .3, .34, .36, .44)],
                         [["Frame 3"], ["Frame 3"], ["Frame 2", "Frame 3"], ["Frame 2"], ["Frame 2"], ["Frame 1", "Frame 2"], ["Frame 1"], ["Frame 1"]], "The next one is there a moment early")
        for clip in ("idle", "walk", "sway", "back"):
            for k in range(60):
                self.assertIn(len(self.shown(clip, self.length(clip) * k / 60)), (1, 2), "Two only for the moment in which they change")
        said = self.inspect(out)
        self.assertEqual((said["ok"], said["joints"], said["triangles"]), (True, 4, 13))

    def boards(self, name="Hero.aseprite", data=None, **how):
        """For each frame: its joint, where that starts from, and the corners of its front and back board."""
        glb = adopt_glb.Glb(self.open(name, data or samples.ase(), **how))
        rows = glb.doc["meshes"][0]["primitives"][0]["attributes"]
        read = lambda key, kind, n: [struct.unpack_from(f"<{n}{kind}", raw := bytes(self.raw(glb, rows[key])), i * struct.calcsize(f"{n}{kind}")) for i in range(glb.doc["accessors"][rows[key]]["count"])]    # noqa: E731, F841
        points, joints = read("POSITION", "f", 3), [j[0] for j in read("JOINTS_0", "H", 4)]
        return [(glb.doc["nodes"][k]["translation"], [p for p, j in zip(points, joints) if j == k]) for k in range(1, max(joints) + 1)]

    def raw(self, glb, index):
        accessor = glb.doc["accessors"][index]
        view = glb.doc["bufferViews"][accessor["bufferView"]]
        at = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        return glb.bin[at:at + view["byteLength"]]

    def test_a_growing_frame_stays_behind_the_whole_one(self):
        """The players blend poses, so the next frame is small for a moment. From both sides the whole one has to cover it."""
        depth = lambda corners: {round(abs(p[2]), 5) for p in corners}    # noqa: E731
        seen = self.boards()
        for middle, corners in seen:
            self.assertEqual((len(corners), sorted({p[2] > 0 for p in corners}), len(depth(corners)), middle[2]), (8, [False, True], 1, 0))
            self.assertTrue(-.625 < middle[0] < .625 and 0 < middle[1] < 1, "It grows from the middle of what it shows")
        self.assertNotEqual(depth(seen[1][1]), depth(seen[2][1]), "The two frames of the walk are whole together for a moment, and do not lie in one plane")
        # Also with many frames a small one stays between the boards of any other.
        sheet = pictures.png(200, 4, 4, b"".join(b"\0" + b"".join(bytes((x // 2 + 1, y, 9, 255)) for x in range(200)) for y in range(4)))
        many = self.boards("Long.png", sheet, frames="50x1")
        self.assertEqual(len(many), 50)
        whole = [min(depth(c)) for _, c in many]
        self.assertTrue(all(a != b for a, b in zip(whole, whole[1:] + whole[:1])))
        self.assertLess(max(whole) * .75, min(whole))

    def test_a_figure_from_the_side_stands_along_its_way(self):
        flat = self.boards()
        for faces, side in (("right", 1), ("left", -1)):
            for (_, a), (_, b) in zip(flat, self.boards(faces=faces)):
                for (x, y, z), turned in zip(a, b):
                    for have, want in zip(turned, (-side * z, y, side * x)):
                        self.assertAlmostEqual(have, want, 6)
            self.assertEqual(self.note["opened"]["faces"], faces)
            self.assertIn("mirrored on the way back", " ".join(self.note["changed"]))
        self.assertIn("frames=1x1", self.refuse("Sign.png", samples.png(), faces="left"))

    def test_a_sprite_that_only_walks_has_its_full_size(self):
        """The players measure a figure without a standing pose by the mean of its walk."""
        for tags in ((("walk", 0, 2, 0),), (("run", 0, 2, 0),), (("idle", 0, 0, 0), ("walk", 1, 2, 0)), ()):
            with self.subTest(tags):
                said = self.inspect(self.open("Hero.aseprite", samples.ase(tags=tags)))
                self.assertEqual((said["ok"], said["standing_half_xz"][0]), (True, .625))

    def test_tilemaps_and_groups(self):
        layer = struct.pack("<HHHHHHB3x", 1, 2, 0, 0, 0, 0, 255) + struct.pack("<H", 5) + b"Tiles" + struct.pack("<I", 0)
        tiles = b"".join(bytes(c) * 4 for c in ((0, 0, 0, 0), (9, 9, 9, 255)))
        packed = zlib.compress(tiles)
        tileset = struct.pack("<IIIHHh14x", 0, 2, 2, 2, 2, 1) + struct.pack("<H", 1) + b"T" + struct.pack("<I", len(packed)) + packed
        grid = zlib.compress(struct.pack("<4I", 1, 0, 0, 1))
        cel = struct.pack("<HhhBHh5xHHHIIII10x", 3, 4, 2, 255, 3, 0, 2, 2, 32, 0x1fffffff, 0x80000000, 0x40000000, 0x20000000) + grid
        one = intake_sprite.read_ase(samples.ase(frames=1, tags=(), hidden=False, extra=[(chunk(0x2023, tileset) + chunk(0x2004, layer), chunk(0x2005, cel))]))
        black = {(x, y) for y in range(10) for x in range(12) if one.frames[0][(y * 12 + x) * 4:(y * 12 + x) * 4 + 4] == bytes((9, 9, 9, 255))}
        self.assertEqual(black, {(4, 2), (5, 2), (4, 3), (5, 3), (6, 4), (7, 4), (6, 5), (7, 5)})

    def sheet(self, **more):
        """Two frames of 4 x 2 pixels. The second lies on its side and has lost its empty left column."""
        colours = {(0, 0): 10, (1, 0): 20, (2, 0): 30, (3, 0): 40, (0, 1): 50, (1, 1): 60, (2, 1): 70, (3, 1): 80,
                   (6, 0): 11, (5, 0): 21, (6, 1): 12, (5, 1): 22, (6, 2): 13, (5, 2): 23}
        rows = b"".join(b"\0" + b"".join(bytes((colours[x, y], 0, 0, 255)) if (x, y) in colours else bytes(4) for x in range(8)) for y in range(4))
        self.put("Hero.png", pictures.png(8, 4, 4, rows))
        frame = lambda x, y, w, h, **own: {"frame": {"x": x, "y": y, "w": w, "h": h}, "rotated": False, "trimmed": False, "sourceSize": {"w": 4, "h": 2}, "duration": 200, **own}
        return json.dumps({"frames": {"hero 0.png": frame(0, 0, 4, 2), "hero 1.png": frame(5, 0, 3, 2, rotated=True, trimmed=True, spriteSourceSize={"x": 1, "y": 0, "w": 3, "h": 2})},
                           "meta": {"image": "Hero.png", "frameTags": [{"name": "run", "from": 0, "to": 1, "direction": "forward"}]}, **more}).encode()

    def test_a_sheet_with_json_turns_and_moves_its_frames_back(self):
        from intake_files import Beside, Folder
        self.put("Hero.json", self.sheet())
        beside = Beside(Folder(self.home), "Hero.json")
        one = intake_sprite.read_sheet(beside.get("Hero.json"), beside, pictures.Shop(self.home, ROOT / "bin/picture"))
        self.assertEqual([[f[k * 4] for k in range(8)] for f in one.frames], [[10, 20, 30, 40, 50, 60, 70, 80], [0, 11, 12, 13, 0, 21, 22, 23]])
        self.open("Hero.json")
        self.assertEqual((self.note["opened"]["clips"], self.note["opened"]["frames"], self.note["files"]), (["run"], 2, 2))
        self.assertEqual(self.length("run"), .4)
        self.assertIn("Put it beside the JSON", self.refuse("Alone.json", self.sheet().replace(b"Hero.png", b"Gone.png")))
        self.assertIn("lies outside its picture", self.refuse("Hero.json", self.sheet().replace(b'"x": 5', b'"x": 7')))

    def test_a_plain_sheet_in_rows_and_columns(self):
        self.open("run.png", samples.png(), frames="4x2", fps=8)
        self.assertEqual((self.note["opened"]["frames"], self.length("run")), (8, 1))
        self.assertIn("frames, fps and faces belong", self.refuse("box.obj", samples.obj(""), frames="4x2"))
        self.assertIn("Leave how.frames out", self.refuse("Hero.ase", samples.ase(), frames="4x2"))
        self.assertIn("does not divide", self.refuse("Run.png", samples.png(), frames="3x3"))

    def test_damage_is_a_sentence_and_never_a_crash(self):
        random.seed(23)
        refused = 0
        for good, read in ((samples.ase(), intake_sprite.read_ase), (samples.ase(8), intake_sprite.read_ase)):
            for _ in range(250):
                raw = bytearray(good)
                for _ in range(random.randint(1, 5)):
                    raw[random.randrange(len(raw))] = random.randrange(256)
                try:
                    read(bytes(raw[:random.choice((len(raw), len(raw), random.randrange(len(raw))))]))
                except ValueError as error:
                    refused += 1
                    self.assertRegex(str(error), "[.]$")
        self.assertGreater(refused, 150)


class Drawings(Case):
    def paint(self, body, box="0 0 100 100", side=100, head=""):
        wide, high, raw, lost = intake_svg.flat(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="{box}" {head}>{body}</svg>'.encode(), side)
        self.lost = " ".join(lost)
        return lambda x, y: tuple(raw[(y * wide + x) * 4:(y * wide + x) * 4 + 4])

    def test_shapes_and_who_covers_whom(self):
        at = self.paint('<rect x="10" y="10" width="50" height="50" fill="red"/><circle cx="60" cy="60" r="20" fill="#0f0"/><path d="M0 90h20v10H0z" fill="rgb(0,0,255)"/>'
                        '<path d="M70 5h20v20H70zM75 10h10v10H75z" fill-rule="evenodd"/><polygon points="80,80 99,80 99,99" style="fill:gold"/>')
        self.assertEqual([at(20, 20), at(55, 55), at(75, 60), at(5, 95), at(72, 7), at(80, 15), at(97, 82), at(50, 5)],
                         [(255, 0, 0, 255), (0, 255, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (0, 0, 0, 255), (0, 0, 0, 0), (255, 215, 0, 255), (0, 0, 0, 0)])
        self.assertEqual(self.lost, "")

    def test_edges_have_the_share_that_the_shape_covers(self):
        at = self.paint('<rect x="10.25" y="10" width="20" height="20"/><path d="M50 50h20v20z"/>')
        self.assertEqual((at(10, 15)[3], at(30, 15)[3], at(11, 15)[3]), (191, 64, 255))
        self.assertAlmostEqual(at(60, 60)[3], 128, delta=2)

    def test_lines_gaps_and_corners(self):
        at = self.paint('<path d="M10 20h80" stroke="red" stroke-width="10" stroke-dasharray="20 10"/><path d="M20 80V50H60" fill="none" stroke="blue" stroke-width="10"/>'
                        '<path d="M80 80V50H95" fill="none" stroke="blue" stroke-width="10" stroke-linejoin="bevel"/><path d="M70 90h1" stroke="lime" stroke-width="10" stroke-linecap="round"/>')
        self.assertEqual([at(x, 20)[3] for x in (15, 35, 45, 65, 75)], [255, 0, 255, 0, 255])
        self.assertEqual((at(16, 46)[3], at(75, 45)[3], at(66, 90)[:3]), (255, 0, (0, 255, 0)))

    def test_paints_groups_clips_and_copies(self):
        at = self.paint('<defs><linearGradient id="a" gradientUnits="userSpaceOnUse" x1="0" x2="100"><stop offset="0" stop-color="#000"/><stop offset="1" stop-color="#fff"/></linearGradient>'
                        '<radialGradient id="b" xlink:href="#a"/><clipPath id="c"><rect x="50" y="0" width="50" height="100"/></clipPath><g id="d"><rect width="10" height="10"/></g></defs>'
                        '<rect width="100" height="20" fill="url(#a)"/><g opacity=".5"><rect y="30" width="20" height="20" fill="red"/><rect y="30" x="10" width="20" height="20" fill="blue"/></g>'
                        '<rect y="60" width="100" height="10" fill="lime" clip-path="url(#c)"/><use xlink:href="#d" x="40" y="80" fill="red"/><g transform="translate(80 80) rotate(90)"><use href="#d" fill="blue"/></g>')
        self.assertAlmostEqual(at(50, 10)[0], 128, delta=2)
        self.assertEqual((at(15, 40), at(5, 40)), ((0, 0, 255, 128), (255, 0, 0, 128)), "A group is see-through as a whole")
        self.assertEqual((at(20, 65)[3], at(70, 65), at(45, 85), at(75, 85)), (0, (0, 255, 0, 255), (255, 0, 0, 255), (0, 0, 255, 255)))
        self.assertIn("under 40%", self.lost)

    def test_styles_of_the_file_and_words_of_illustrator(self):
        at = self.paint('<style>.a{fill:red} rect{fill:lime} #x{fill:blue}</style><rect class="a" width="10" height="10"/><rect x="20" width="10" height="10"/><rect id="x" class="a" x="40" width="10" height="10"/>')
        self.assertEqual([at(x, 5)[:3] for x in (5, 25, 45)], [(255, 0, 0), (0, 255, 0), (0, 0, 255)])
        raw = b'<!DOCTYPE svg PUBLIC "a" "b" [<!ENTITY ns "http://www.w3.org/2000/svg"><!ENTITY red "#ff0000">]><svg xmlns="&ns;" viewBox="0 0 4 2"><rect width="4" height="2" fill="&red;"/></svg>'
        self.assertEqual(intake_svg.flat(raw, 4)[:3], (4, 2, bytes((255, 0, 0, 255)) * 8))

    def test_a_board_shows_no_second_side_through_its_holes(self):
        for name, body, corners in (("Whole.svg", '<rect width="9" height="9"/>', 8), ("Star.svg", '<circle cx="4" cy="4" r="3"/>', 4)):
            self.open(name, f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9">{body}</svg>'.encode())
            part = self.glb.list("meshes")[0]["primitives"][0]
            self.assertEqual((self.glb.list("accessors")[part["attributes"]["POSITION"]]["count"], self.glb.list("materials")[0].get("doubleSided", False)), (corners, corners == 4), name)

    def test_the_same_repeat_again_changes_nothing(self):
        def widest():
            part = self.glb.list("meshes")[0]["primitives"][0]
            return round(max(self.glb.values(part["attributes"]["TEXCOORD_0"])[0]), 4)
        onto = self.put("box.glb", self.open("Box.obj", samples.obj("")))
        sizes = []
        for repeat in (2, 2, 4, None, 2):
            onto = self.put("box.glb", self.open("Bark_BaseColor.png", samples.png(), onto=onto, join="--slot", **({"repeat": repeat} if repeat else {})))
            sizes.append(widest())
        self.assertEqual([round(v / sizes[0], 3) for v in sizes], [1, 1, 2, 2, 1])

    def test_who_made_it(self):
        raw = b"""<svg><metadata><rdf:RDF><cc:Work><dc:title>Oak &amp; ash</dc:title><dc:creator><cc:Agent><dc:title>Mira</dc:title></cc:Agent></dc:creator>
            <cc:license rdf:resource="http://creativecommons.org/licenses/by/4.0/"/></cc:Work></rdf:RDF></metadata></svg>"""
        self.assertEqual(origins.of_file("a.svg", raw), "Oak & ash. Mira. http://creativecommons.org/licenses/by/4.0/")
        self.assertEqual([origins.of_file("a.svg", d) for d in (b"", b"<svg><metadata>", raw.replace(b"creator", b"x").replace(b"license", b"y"))], [""] * 3)

    def test_what_stays_out_has_a_name(self):
        self.paint('<rect width="50" height="50" mask="url(#m)" filter="url(#f)"/><mask id="m"/><filter id="f"/><text>Hi</text><image/>')
        for word in ("masks", "blur", "letters", "pictures"):
            self.assertIn(word, self.lost)
        for name, raw, word in (("Text.svg", b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><text>Hi</text></svg>', "only letters"), ("Cut.svg", b'<svg viewBox="0 0 9 9"><rect wid', "cut off"),
                                ("Page.svg", b"<!doctype html><html><svg></svg></html>", "web page"), ("None.svg", b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 900"><rect/></svg>', "no usable size"),
                                ("Ring.svg", b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><g id="a"><use href="#a"/></g></svg>', "circle")):
            self.assertIn(word, self.refuse(name, raw), name)

    def test_damage_is_a_sentence_and_never_a_crash(self):
        random.seed(23)
        good = (b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs><radialGradient id="a" r=".4" fx=".3"><stop offset=".2" stop-color="red"/><stop offset="1"/></radialGradient></defs>'
                b'<path d="M10 10c5 5 9 1 20 8s3 3 9 9a5 9 30 0 1 9-9q9 9 3 4t1 1z" fill="url(#a)" stroke="blue" stroke-width="3" stroke-dasharray="4 1.5" transform="rotate(20) skewX(4)"/></svg>')
        refused = 0
        for _ in range(400):
            raw = bytearray(good)
            for _ in range(random.randint(1, 5)):
                raw[random.randrange(4, len(raw))] = random.choice(b'0123456789.-e%"<>/ azMcsqtaZ#')
            try:
                intake_svg.flat(bytes(raw), 64)
            except ValueError as error:
                refused += 1
                self.assertRegex(str(error), "[.]$")
        self.assertGreater(refused, 40)

    def test_one_line_with_endless_corners_ends_with_a_sentence(self):
        line = '<svg xmlns="http://www.w3.org/2000/svg" width="99" height="99"><path {} d="M0 0 ' + "L99 99 L0 50 " * 40000 + '"/></svg>'
        for look in ('stroke="#000"', 'fill="#000"'):
            with unittest.mock.patch.object(intake_svg, "SECONDS", 1), self.assertRaisesRegex(ValueError, "too detailed"):
                began = time.monotonic()
                intake_svg.flat(line.format(look).encode())
            self.assertLess(time.monotonic() - began, 6)


class Bc7(Case):
    """Blocks whose pixels are known: they were unpacked by Pillow, which has a reader of its own."""
    BLOCKS = (("6d25cf734c49a1dd273e4d8fab5f5bdb", "3254b8a462118278"),
              ("8e1099ec05e8fdc7c1d734777648ab73", "c480ca5ae0f001df"),
              ("bce201825045e4da32da5e96796b9d30", "49f9b4b35a855a87"),
              ("78e6452f2969cccdc2710c83869ecb79", "45fcec0fd3e6f4d0"),
              ("70fe3fa1ed672c9d538800cb2514a92f", "20aa5dec3ee1a05d"),
              ("a0791818c6ed537281b4ab4d9caf4c24", "62d481164913f834"),
              ("402f36175fd1e7893fdd44cfc0f9efe3", "0de0930bb3d2754a"),
              ("802f85b1627f6ba267abb80acb866e98", "a5005adaa31e140d"))

    def dds(self, wide, high, body, copies=1, form=98):
        return (b"DDS " + struct.pack("<7I44x", 124, 0x1007, high, wide, 0, 0, copies) + struct.pack("<II4s5I", 32, 4, b"DX10", 0, 0, 0, 0, 0)
                + struct.pack("<5I", 0x1000, 0, 0, 0, 0) + struct.pack("<5I", form, 3, 0, 1, 0) + body)

    def test_every_kind_of_block(self):
        for mode, (raw, pixels) in enumerate(self.BLOCKS):
            self.assertEqual(hashlib.sha256(intake_bc7.block(bytes.fromhex(raw))).hexdigest()[:16], pixels, mode)
        self.assertEqual(intake_bc7.block(bytes(16)), bytes(64))

    def test_a_picture_with_smaller_copies(self):
        red, green = (((1 << 6 | v << 7) & (1 << 128) - 1).to_bytes(16, "little") for v in (0x7f | 0x7f << 7 | 0x7f << 42 | 0x7f << 49, 0x7f << 14 | 0x7f << 21 | 0x7f << 42 | 0x7f << 49))
        one = self.dds(6, 4, red + green)
        wide, high, pixels, note = intake_bc7.flat(one)
        self.assertEqual((wide, high, len(pixels), note), (6, 4, 96, None))
        self.assertTrue(pixels[0] > 250 > 5 > pixels[1] and pixels[20] < 5 and pixels[21] > 250)
        with unittest.mock.patch.object(intake_bc7, "LONGEST", 4):
            wide, high, pixels, note = intake_bc7.flat(self.dds(8, 4, red * 2 + green, 2))
        self.assertEqual((wide, high, pixels[1] > 250, note), (4, 2, True, "The picture has 8 x 4 pixels. Its copy with 4 x 2 came in."))
        self.open("Sign.dds", one)
        self.assertEqual((self.note["opened"]["size_m"], self.note["opened"]["format"]), ([1.5, 1, 0], "DDS"))
        self.assertIn("cut off", self.refuse("Sign.dds", one[:-9]))


class Reimport(GameCase):
    """A changed source in a game: everything placed stays, and so do the settings of the import."""

    def put(self, name, data):
        (self.root / "imports").mkdir(exist_ok=True)
        (self.root / "imports" / name).write_bytes(data)

    def add(self, name, revision=None, **more):
        return self.call("add_asset", asset="project_file", file=name, revision=revision or self.call("inspect")["revision"], **more)

    def test_a_drawing_and_a_sprite_change_and_the_game_stays(self):
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><rect width="40" height="20" fill="{}"/></svg>'
        self.put("Sign.svg", svg.format("red").encode())
        self.put("Runner.aseprite", samples.ase())
        self.put("Coin.png", samples.png())
        sign = self.add("Sign.svg")
        hero = self.add("Runner.aseprite", sign["revision"])
        coin = self.add("Coin.png", hero["revision"], how={"frames": "4x2", "fps": 8})
        self.assertEqual((sign["opened"]["size_m"], hero["opened"]["clips"], coin["opened"]["frames"]), ([2, 1, 0], ["idle", "walk"], 8))
        used = coin
        for slot, x in ((sign["added_slot"], 4), (hero["added_slot"], 6), (coin["added_slot"], 8)):
            used = self.call("patch", revision=used["revision"], operations=[{"op": "add", "slot": slot, "x": x, "z": 6, "height": 1, "yaw": 30, "name": f"Drawn {x}"}])
        ident = max(i["id"] for i in used["instances"])
        used = self.call("patch", revision=used["revision"], operations=[{"op": "component", "id": ident, "role": "pickup", "value": 25}])
        kept = self.scene.read_bytes()
        self.put("Sign.svg", svg.format("blue").replace("0 0 40 20", "0 0 40 40").encode())
        self.put("Runner.aseprite", samples.ase(high=12))
        self.put("Coin.png", samples.png(samples.pixels(red=lambda x, y: 20)))
        new = self.add("Sign.svg", used["revision"], replace_model="Sign")
        self.assertIn("shape of the new picture", " ".join(new["changed"]))
        new = self.add("Runner.aseprite", new["revision"], replace_model="Runner")
        self.assertEqual(new["replaced_slot"], hero["added_slot"])
        new = self.add("Coin.png", new["revision"], replace_model="Coin")
        self.assertIn("Used the settings of the import before again: frames=4x2, fps=8", " ".join(new["changed"]))
        self.assertEqual((new["opened"]["frames"], self.scene.read_bytes()), (8, kept))
        self.put("Runner.aseprite", samples.ase()[:300])
        self.refuse("add_asset", asset="project_file", file="Runner.aseprite", replace_model="Runner", revision=new["revision"])
        self.assertEqual(self.scene.read_bytes(), kept)
        self.assertEqual(self.call("replay", revision=new["revision"], plan={"steps": [{"ticks": 60}]})["status"], "playing")

    def test_a_picture_goes_onto_a_figure_without_texture_coordinates(self):
        """Its colours and weights are whole numbers, and stay so."""
        self.put("Coat.png", samples.png())
        worn = self.add("Coat.png", replace_model="Hero")
        self.assertTrue(worn["joined"])
        said = json.loads(subprocess.run([ROOT / "bin/character", "inspect", self.root / worn["model"]], capture_output=True).stdout)
        self.assertTrue(said["ok"] and said["joints"] and "idle" in said["clips"])


if __name__ == "__main__":
    unittest.main()
