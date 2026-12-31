"""Fonts of a game: the reader, the sheet for the desktop players, and the way through the public tools into both exports."""
import ctypes.util
import json
from pathlib import Path
import random
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import font_tools  # noqa: E402
import intake_font  # noqa: E402
import intake_samples as samples  # noqa: E402
import project_mcp  # noqa: E402
import web_export  # noqa: E402
from test_game_mcp import GameCase  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def rows_of(sheet):
    return [struct.unpack_from("<HHBBbbH", sheet, 12 + 10 * k) for k in range(450)]


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def read(self, raw, use="text"):
        (self.home / use).write_bytes(raw)
        said = intake_font.work(self.home, ROOT, {"files": {use: use}})["fonts"][use]
        return said, (self.home / "sheet.font").read_bytes()

    def test_three_kinds_give_the_same_letters(self):
        for raw in (samples.font(), samples.font(otf=True), samples.font(otf=True, woff=True), samples.font(woff=True)):
            said, sheet = self.read(raw)
            self.assertEqual((said["name"], said["caps"], said["forbids"]), ("Block Test Regular", .7, False))
            self.assertIn("SIL Open Font License", said["notes"])
            self.assertEqual((sheet[:4], int.from_bytes(sheet[4:8], "little")), (b"PXF1", zlib.crc32(sheet[8:])))
            rows, high = rows_of(sheet), int.from_bytes(sheet[10:12], "little")
            self.assertEqual(len(sheet), 12 + 4500 + 2048 * high)
            for x, y, wide, tall, *_ in rows:
                self.assertTrue(x + wide + 2 <= 2048 and y + tall + 2 <= high)
            # A capital is as high as in the built-in font. Advances are counted in sixteenths.
            scale = 35 / 700
            capital, small = rows[ord("A") - 32], rows[ord("a") - 32]
            self.assertEqual((capital[3], capital[6]), (35, round(600 * scale * 16)))
            self.assertEqual(small[3], 25)
            # The hole is empty and the block is full.
            x, y, wide, tall, *_ = capital
            at = 12 + 4500
            self.assertEqual(sheet[at + (y + tall // 6) * 2048 + x + wide // 2], 255)
            self.assertLess(sheet[at + (y + tall - 11) * 2048 + x + wide // 2], 5)
            # Titles keep the built-in letters, and so do signs that the font lacks.
            built = intake_font.built_in(ROOT)[0]
            self.assertEqual([r[2:] for r in rows[225:]], [tuple(r[2:]) for r in built[225:450]])
            self.assertIn("…", said["missing"])

    @unittest.skipUnless(ctypes.util.find_library("brotlidec"), "Needs libbrotlidec")
    def test_woff2_gives_the_same_letters(self):
        for otf in (False, True):
            plain = samples.font(otf=otf)
            want = self.read(plain)
            for short in (True, False):
                with self.subTest(otf=otf, short=short):
                    packed = samples.woff2(plain, short)
                    self.assertEqual(self.read(packed), want)
                    opened = (self.home / "text.plain").read_bytes()
                    self.assertEqual(self.read(opened), want, "The file that goes into the game")
                    whole = opened + b"\0" * (-len(opened) % 4)
                    self.assertEqual(sum(struct.unpack(f">{len(whole) // 4}I", whole)) & 0xffffffff, 0xb1b0afba)
        with self.assertRaisesRegex(ValueError, "cut off"):
            self.read(packed[:-900])
        random.seed(57)
        good = samples.woff2(samples.font(characters=[65, 0xc4]))
        for _ in range(150):
            raw = bytearray(good)
            for _ in range(random.randint(1, 5)):
                raw[random.randrange(len(raw))] = random.randrange(256)
            try:
                self.read(bytes(raw))
            except ValueError as error:
                self.assertRegex(str(error), "[.]$")

    def test_a_letter_made_of_another_one(self):
        rows = rows_of(self.read(samples.font())[1])
        self.assertEqual(rows[95 + 0xc4 - 160][3], 18)      # Half of 35, moved by 2 pixels.

    def test_messages(self):
        for raw, words in ((b"wOF2" + bytes(60), "WOFF2 font is damaged"), (samples.font()[:900], "cut off"), (samples.font(characters=[*range(65, 91)]), "only .* of the 225"),
                           (b"\0\1\0\0" + bytes(40), "no cmap table")):
            with self.assertRaisesRegex(ValueError, words):
                self.read(raw)

    def test_damage_is_a_sentence_and_never_a_crash(self):
        random.seed(53)
        refused = 0
        for good in (samples.font(), samples.font(otf=True), samples.font(woff=True)):
            for _ in range(60):
                raw = bytearray(good)
                for _ in range(random.randint(1, 12)):
                    raw[random.randrange(len(raw))] = random.randrange(256)
                try:
                    self.read(bytes(raw[:random.choice((len(raw), len(raw), random.randrange(len(raw))))]))
                except ValueError as error:
                    refused += 1
                    self.assertRegex(str(error), r"[.]$")
        self.assertGreater(refused, 40)


class ToolTests(GameCase):
    def setUp(self):
        super().setUp()
        (self.root / "imports").mkdir(exist_ok=True)

    def add(self, name, data, revision=None, **more):
        (self.root / "imports" / name).write_bytes(data)
        return self.call("add_asset", asset="project_file", file=name, revision=revision or self.call("inspect")["revision"], **more)

    def test_two_fonts_check_undo_and_exports(self):
        (self.root / "imports/OFL.txt").write_text("The licence text beside the font.")
        before = self.meta.read_bytes()
        seen = self.add("Block One.ttf", samples.font(), dry_run=True)
        self.assertEqual((seen["font"]["use"], self.meta.read_bytes()), ("text and title", before))
        self.assertFalse((self.root / "fonts").exists())
        first = self.add("Block One.ttf", samples.font())
        both = self.add("Second.otf", samples.font(otf=True, names={4: "Second Black"}), first["revision"], how={"use": "title"})
        own = json.loads(self.meta.read_text())["font"]
        self.assertEqual((own["text"]["name"], own["title"]["name"]), ("Block Test Regular", "Second Black"))
        self.assertIn("The licence text beside the font.", (self.root / own["text"]["notes"]).read_text())
        self.assertNotIn("font_file", str(self.call("check")["issues"]))
        # The desktop export takes the letters and the notes, never the font file.
        files, entry = font_tools.shipped(json.loads(self.meta.read_text()))
        self.assertEqual((entry, sorted({ending for ending, _ in files.values()})), ({"sheet": own["sheet"]}, [".font", ".txt"]))
        # The page has both files, for the right texts.
        style, notes = font_tools.web(self.root, json.loads(self.meta.read_text()), project_mcp.read, web_export.store(None))
        css = style((ROOT / "browser/play/style.css").read_text())
        self.assertRegex(css, r'h1\{font:[^}]*"Game title",Anton')
        self.assertRegex(css, r'body\{[^}]*"Game text",Barlow')
        self.assertIn("data:font/otf;base64,", css)
        self.assertIn("SIL Open Font License", notes)
        (self.root / own["title"]["file"]).unlink()
        self.assertIn("missing in fonts/", str(self.call("check")["issues"]))
        back = self.call("revert", revision=both["revision"], snapshot=both["snapshot"])
        self.assertEqual(back["font"]["title"]["name"], "Block Test Regular")
        self.assertEqual(json.loads(self.meta.read_text())["font"], back["font"])

    def test_advice_and_refusals(self):
        rev = self.base["revision"]
        said = self.add("Locked.ttf", samples.font(embed=2, names={0: "", 13: "", 14: ""}), rev, dry_run=True)
        self.assertIn("must not be embedded", " ".join(said["left_out"]))
        (self.root / "imports/Web.woff2").write_bytes(b"wOF2" + bytes(60))
        for how, words in (({}, "WOFF2"), ({"use": "music"}, "font takes")):
            self.assertRegex(self.refuse("add_asset", asset="project_file", file="Web.woff2", revision=rev, how=how), words)
        self.assertIn("takes no slot", self.refuse("add_asset", asset="project_file", file="Locked.ttf", revision=rev, slot=0))

    def test_an_old_or_damaged_entry(self):
        self.assertEqual(font_tools.files({}), {})
        self.assertIn("damaged", str(font_tools.findings(self.root, {"font": {"sheet": "../x.font"}})))


if __name__ == "__main__":
    unittest.main()
