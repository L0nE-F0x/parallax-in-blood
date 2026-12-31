"""Translations from PO files and tables, through project_add_asset into the second language of a level."""
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import intake  # noqa: E402
import intake_words  # noqa: E402
import word_tools  # noqa: E402
from test_game_mcp import GameCase  # noqa: E402

HEAD = '''# Words of a small game.
msgid ""
msgstr ""
"Language: id\\n"
"Last-Translator: Sari Dewi <sari@example.org>\\n"
"Content-Type: text/plain; charset=UTF-8\\n"

'''


def po(pairs, head=HEAD):
    return (head + "\n".join(f"{mark}msgid {json.dumps(old, ensure_ascii=False)}\nmsgstr {json.dumps(new, ensure_ascii=False)}\n" for old, new, mark in ((*p, "")[:3] for p in pairs))).encode()


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def read(self, raw, form="po"):
        (self.home / "a").write_bytes(raw)
        return intake_words.work(self.home, {"name": "a", "form": form})

    def test_every_part_of_a_po_file(self):
        raw = HEAD.encode() + '''#. For the translator
#: play.c:12
#, c-format, fuzzy
msgctxt "goal"
msgid "Find the "
"red\\tkey"
msgstr "Cari \\"kunci\\"\\n"
"merah"

msgid "One gem"
msgid_plural "# gems"
msgstr[0] "Permata"
msgstr[1] "# permata"
#~ msgid "Old"
#~ msgstr "Lama"
'''.encode()
        said = self.read(raw)
        self.assertEqual((said["head"]["language"], said["rows"]), ("id", [["goal", "Find the red\tkey", 'Cari "kunci"\nmerah', True], ["", "One gem", "Permata", False]]))
        self.assertEqual(self.read(raw.replace(b"\n", b"\r\n"))["rows"], said["rows"])
        self.assertEqual(self.read('msgid "a"\nmsgstr "b\u2028c\x85d"\n'.encode())["rows"], [["", "a", "b\u2028c\x85d", False]])
        latin = HEAD.replace("UTF-8", "ISO-8859-1").encode() + 'msgid "Key"\nmsgstr "Schlüssel"\n'.encode("latin-1")
        self.assertEqual(self.read(latin)["rows"], [["", "Key", "Schlüssel", False]])

    def test_tables(self):
        for raw in (b"keys,en,id\nGOAL,\"Go, now\",Pergi\n", "\ufeffkeys;en;id\r\nGOAL;Go, now;Pergi\r\n".encode(), "keys\ten\tid\nGOAL\tGo, now\tPergi\n".encode("utf-16")):
            self.assertEqual(self.read(raw, "csv"), {"ok": True, "head": ["keys", "en", "id"], "rows": [["GOAL", "Go, now", "Pergi"]]})

    def test_damage_is_a_sentence(self):
        for raw, form, words in ((b'msgid "a', "po", "Line 1 is damaged"), (b'msgid "a"\n', "po", "cut off after"), (b"", "po", "empty"), (b'"a"\n', "po", "Line 1 is damaged"),
                                 (b'msgid "a"\nmsgstr "b"\n<html>', "po", "Line 3 is no line"), (b"keys,en\na,b,c\n", "csv", "Line 2 has 3 cells"), (b'keys,en\na,"b', "csv", "damaged")):
            with self.subTest(raw), self.assertRaisesRegex(ValueError, words):
                self.read(raw, form)
        whole, dice = po([("Start", "Mulai"), ("Quit", "Keluar")]), random.Random(5)
        for n in range(300):
            raw = bytearray(whole[:dice.randrange(len(whole))] if n % 2 else whole)
            for _ in range(dice.randrange(1, 6)):
                if raw:
                    raw[dice.randrange(len(raw))] = dice.randrange(256)
            for form in ("po", "csv"):
                try:
                    self.read(bytes(raw), form)
                except ValueError as error:
                    self.assertRegex(str(error), r"^[A-Z].*\.$")

    def test_letters_and_languages(self):
        for text, code, want in (("Über  Fuß", "de", "Ueber Fuss"), ("Él está aquí…", "es", "El esta aqui..."), ("“Søk” – gå", "no", '"Sok" - ga'), ("łódź ~ 5", "pl", "lodz - 5"), ("Привет", "ru", None), ("鍵", "ja", None)):
            self.assertEqual(word_tools.drawn(text, code)[0], want)
        for word, want in (("de_DE", ("de", "Deutsch")), ("Indonesian (id)", ("id", "Indonesia")), ("French", ("fr", "Francais")), ("Español", ("es", "Espanol")), ("ja", ("ja", "")), ("Price", ("", ""))):
            self.assertEqual(word_tools.language(word), want, word)
        self.assertEqual(len(word_tools.menu_defaults()), 70)
        for raw, name, want in ((HEAD.encode(), "a.po", ("words", "po")), (b"PK\3\4", "a.po", ("archive", "zip")), (b"title: Start\n---\n", "a.yarn", ("other", "yarn")), (b"=== start ===", "a.ink", ("other", "ink"))):
            self.assertEqual(intake.sniff(raw, name), want)
        for form in ("yarn", "ink"):
            self.assertIn("choose", intake.advice(form))


class ToolTests(GameCase):
    def setUp(self):
        super().setUp()
        self.imports = self.root / "imports"
        self.imports.mkdir(exist_ok=True)
        self.patch({"op": "text", "index": 1, "value": "Gather five gems"}, {"op": "text", "index": 6, "value": "The gate is open"}, {"op": "text", "index": 7, "value": "[A>=1?Pay the smith|Find a coin]"},
                   {"op": "text", "index": 47, "value": "Need # more"}, {"op": "text", "index": 37, "value": "Coins"})

    def add(self, name, raw, **more):
        (self.imports / name).write_bytes(raw)
        return self.call("add_asset", asset="project_file", file=name, revision=self.call("inspect")["revision"], **more)

    def no(self, name, raw, **more):
        (self.imports / name).write_bytes(raw)
        return self.refuse("add_asset", asset="project_file", file=name, revision=self.call("inspect")["revision"], **more)

    def texts(self):
        return {t["index"]: t["value"] for t in self.call("inspect")["game"]["texts"]}

    def digest(self):
        return self.call("replay", plan={"steps": [{"ticks": 60, "z": -100}]}, include_image=False)["digest"]

    def test_a_po_file_fills_the_second_language_and_a_new_version_changes_only_that(self):
        before, texts = self.digest(), self.texts()
        pairs = [("Gather five gems", "Kumpulkan lima permata"), ("The gate is open", "Gerbang terbuka"), ("[A>=1?Pay the smith|Find a coin]", "[A>=1?Bayar pandai besi|Cari koin]"),
                 ("Need # more", "Kurang # lagi"), ("Coins", "Koin"), ("Start", "Mulai"), ("Quit", "Keluar"), ("Resume", "Lanjut", "#, fuzzy\n"), ("Not in this level", "Tidak ada")]
        first = self.add("id.po", po(pairs))
        now = self.texts()
        self.assertEqual({i: now[i] for i in (51, 56, 57, 97, 87, 99, 101, 109)}, {51: "Kumpulkan lima permata", 56: "Gerbang terbuka", 57: "[A>=1?Bayar pandai besi|Cari koin]", 97: "Kurang # lagi",
                                                                                 87: "Koin", 99: "Indonesia", 101: "Mulai", 109: "Keluar"})
        self.assertEqual({i: now[i] for i in texts}, texts)
        self.assertEqual((first["words"]["written"], first["words"]["language"], first["translated_by"]), (7, "Indonesia", "Sari Dewi"))
        self.assertNotIn("@", json.dumps(first))
        self.assertIn("1 entry is marked fuzzy", " ".join(first["left_out"]))
        self.assertIn("1 entry fits no text", " ".join(first["left_out"]))
        self.assertIn("menu_resume 112", first["still_original"])
        self.assertEqual(self.digest(), before)
        self.assertIn("Nothing changed", self.no("id.po", po(pairs)))
        self.patch({"op": "text", "index": 1, "alternate": True, "value": "Ambil lima permata"})      # By hand, and then a new version of the file.
        pairs[1] = ("The gate is open", "Gerbang sudah terbuka")
        pairs[0] = ("Gather five gems", "")
        second = self.add("id.po", po(pairs))
        self.assertEqual((second["words"]["written"], self.texts()[56], self.texts()[51]), (1, "Gerbang sudah terbuka", "Ambil lima permata"))

    def test_what_does_not_fit_keeps_the_original(self):
        said = self.add("de.po", po([("Coins", "Goldmünzenvorrat"), ("Need # more", "Noch mehr"), ("[A>=1?Pay the smith|Find a coin]", "Such eine Münze"), ("The gate is open", "Das Tor ist geöffnet"),
                                     ("Start", "Начать")], HEAD.replace("Language: id", "Language: de")))
        told = " ".join(said["left_out"])
        for words in ("item_a 37 (17 of 10 letters)", "need 47, message 7", "1 translation has letters that the players cannot draw yet", "1 translation lost its accents"):
            self.assertIn(words, told)
        now = self.texts()
        self.assertEqual((now[56], now[99], [i for i in (87, 97, 57, 101) if i in now]), ("Das Tor ist geoeffnet", "Deutsch", []))
        for raw, words in ((po([("Start", "Начать")]), "cannot draw yet"), (po([("Start", "")]), "no translations yet"), (po([("Begin", "Mulai")]), "No entry of a.po fits"), (po([("Start", "Mulai")])[:-4], "is damaged"),
                           (po([("Coins", "Uang logam emas")]), "Too long")):
            self.assertIn(words, self.no("a.po", raw))
        self.assertIn("how.language is for translations", self.no("a.csv", b"model,x,z\nblock,1,2\n", how={"language": "id"}))
        self.assertIn("of how only language", self.no("a.po", po([("Start", "Mulai")]), how={"tile": 2}))

    def test_a_table_with_several_languages(self):
        raw = "keys,en,id,fr\nGOAL_1,Gather five gems,Kumpulkan lima permata,Ramassez cinq gemmes\nGATE,The gate is open,Gerbang terbuka,La porte est ouverte\n".encode()
        self.assertIn("has 2 translations: id, fr", self.no("words.csv", raw))
        said = self.add("words.csv", raw, how={"language": "French"})
        now = self.texts()
        self.assertEqual((now[51], now[56], now[99], now[49], said["words"]["written"]), ("Ramassez cinq gemmes", "La porte est ouverte", "Francais", "English", 2))
        self.assertIn("no column for Dutch", self.no("words.csv", raw, how={"language": "Dutch"}))
        self.add("words.csv", raw, how={"language": "id"})
        self.assertEqual((self.texts()[51], self.texts()[99]), ("Kumpulkan lima permata", "Indonesia"))

    def test_a_table_with_nothing_but_two_languages(self):
        self.add("words.csv", b"en,id\nThe gate is open,Gerbang terbuka\nStart,Mulai\n")          # id is a language here, and no number of a placement.
        now = self.texts()
        self.assertEqual((now[56], now[101], now[49], now[99]), ("Gerbang terbuka", "Mulai", "English", "Indonesia"))
        gem = self.call("inspect")["instances"][1]
        moved = self.add("move.csv", f"id,x\n{gem['id']},{gem['x'] + 1}\n".encode())
        self.assertEqual((moved["placed"]["changed"], next(p["x"] for p in moved["instances"] if p["id"] == gem["id"])), (1, gem["x"] + 1))

    def test_a_table_that_names_the_places_writes_both_languages(self):
        said = self.add("words.csv", b"key;English;Indonesian\ngoal;Bring six gems;Bawa enam permata\nmessage 8;Well done;Bagus\n9;Hurry;Cepat\nmenu start;Start;Mulai\n")
        now = self.texts()
        self.assertEqual([now[i] for i in (1, 51, 8, 58, 9, 59, 101)], ["Bring six gems", "Bawa enam permata", "Well done", "Bagus", "Hurry", "Cepat", "Mulai"])
        self.assertEqual((said["words"]["originals_changed"], now[49], now[99]), (3, "English", "Indonesia"))
        placed = self.add("trees.csv", b"model,x,z\nblock,2,5\n", how={"models": {"block": 0}})         # A table of placements stays one.
        self.assertEqual(placed["placed"]["added"], 1)


if __name__ == "__main__":
    unittest.main()
