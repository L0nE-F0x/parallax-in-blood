"""A game with levels as one browser export, and the list of levels in the project file: PLAY.md section 14."""
import base64
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import game_tools  # noqa: E402
import player  # noqa: E402
import project_mcp as pm  # noqa: E402
import test_levels  # noqa: E402
import web_export  # noqa: E402
import web_serve  # noqa: E402

LEVELS = [{"scene": "scene.pxs", "name": "The climb"}, {"scene": "levels/yard.pxs", "name": "The yard"},
          {"scene": "levels/waves.pxs", "name": "Last stand"}]


class WebLevels(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.root = self.dir / "Trio"
        (self.root / "levels").mkdir(parents=True)
        (self.root / "assets").mkdir()
        models = [f"assets/{p.name}" for p in test_levels.write_models(self.root / "assets")]
        self.doc = {"schema": 1, "project": "Trio", "engine_version": "0.1.0", "blood_toolchain": "0.0.24", "world": "grid",
                    "play": "game", "scene": "scene.pxs", "model": models[0], "second": models[1], "asset2": models[2], "asset3": models[3]}
        for row, name in zip(LEVELS, test_levels.Levels.NAMES):
            (self.root / row["scene"]).write_bytes((test_levels.SAMPLES / name).read_bytes())
        self.write(levels=LEVELS)

    def write(self, **more):
        (self.root / "parallax.json").write_text(json.dumps({**self.doc, **more}))

    def data(self, page):
        return json.loads(re.search('<script type="application/json" id="px-data">(.*?)</script>', page.read_text(), re.S)[1])

    def test_one_reader_names_every_level_and_every_mistake(self):
        self.assertEqual(player.levels(self.doc), [("scene.pxs", None)])
        self.assertEqual(player.levels({**self.doc, "levels": LEVELS}), [(r["scene"], r["name"]) for r in LEVELS])
        first, second, third = LEVELS
        few, shape, path = "2 to 12", "^Level 2 needs a scene and a name", "^Level 2 needs a scene: a .pxs"
        cases = [(None, few), ([], few), (7, few), ({}, few), ([first], few), ([first] * 13, few),
                 ([first, 3], shape), ([first, {"scene": "b.pxs"}], shape), ([first, {**second, "x": 1}], shape),
                 ([first, second, {**second, "name": "Again"}], "^Level 3 uses levels/yard.pxs, which another"),
                 ([first, first], "^Level 2 uses scene.pxs"), ([second, first], "^Level 1 must be the scene of the project, scene.pxs")]
        cases += [([first, {**second, "scene": bad}], path) for bad in
                  ("../b.pxs", "a/../b.pxs", "./b.pxs", "/b.pxs", "a//b.pxs", "a./b.pxs", "a /b.pxs", "c:b.pxs", "a\\b.pxs", "a\nb.pxs",
                   "a\x7fb.pxs", "b.glb", "", 5, None, "a" * 1021 + ".pxs")]
        cases += [([first, {**second, "name": bad}], "^Level 2 needs a name of 1 to 40") for bad in ("", " ", "   ", "a" * 41, 5, None)]
        cases += [([first, {**second, "name": bad}], "^The name of level 2") for bad in ("Caf\u00e9", "Yard\n", "a\tb", "a\x7f")]
        for rows, why in cases:
            with self.subTest(why=why, rows=rows), self.assertRaisesRegex(ValueError, why):
                player.levels({**self.doc, "levels": rows})
        self.assertEqual(player.levels({**self.doc, "levels": [first, {"scene": "a" * 1020 + ".pxs", "name": "~" * 40}]})[1][1], "~" * 40)
        with self.assertRaisesRegex(ValueError, 'levels needs "play":"game"'):
            player.levels({**self.doc, "play": "free", "levels": LEVELS})

    def test_a_project_reads_all_its_scenes_and_sees_changes_in_each(self):
        project = pm.Project(self.root)
        self.assertEqual([(name, path.name) for name, path, _ in project.levels],
                         [("The climb", "scene.pxs"), ("The yard", "yard.pxs"), ("Last stand", "waves.pxs")])
        yard = self.root / "levels/yard.pxs"
        text = yard.read_bytes()
        yard.write_bytes(text.replace(b"\n", b"\n ", 1))
        with self.assertRaisesRegex(ValueError, "^Level 2: "):
            pm.Project(self.root)
        yard.write_bytes(text)
        self.assertNotEqual(pm.Project(self.root).revision, project.revision)
        project.stage(self.dir / "copy")
        self.assertEqual((self.dir / "copy/levels/waves.pxs").read_bytes(), (self.root / "levels/waves.pxs").read_bytes())
        for path, why in (("levels/none.pxs", "Level 2: none.pxs is missing"), ("levels/.yard.pxs", "Level 2: Unsafe")):
            self.write(levels=[LEVELS[0], {"scene": path, "name": "Gone"}])
            with self.assertRaisesRegex(ValueError, why) as caught:
                pm.Project(self.root)
            self.assertNotIn(str(self.dir), str(caught.exception))

    def test_one_export_holds_all_levels_and_plays_like_the_project(self):
        for kind in ("html", "folder"):
            out = self.dir / ("page.html" if kind == "html" else "page")
            report = web_export.local(ROOT, self.root, out, output_format=kind)
            self.assertTrue(report["checked"]["replayed"])
            if kind == "html":
                data = self.data(out)
                payload = base64.b64decode(data["payload"].partition(",")[2])
            else:
                files = web_serve.snapshot(out)
                data = json.loads(files[json.loads(files[web_serve.MANIFEST])["scene"]])
                payload = files[data["payload"]]
            self.assertEqual(payload[:4], b"PXL1")
            self.assertEqual([level["name"] for level in data["levels"]], [r["name"] for r in LEVELS])
            self.assertTrue(all(set(level) - {"ruleIds"} == {"name", "placements", "texts", "settings", "light"} for level in data["levels"]))
            self.assertFalse({"placements", "texts", "settings", "light"} & set(data))
            self.assertEqual([a["slot"] for a in data["assets"]], sorted({p["slot"] for lv in data["levels"] for p in lv["placements"]}))
        # The page is refused when a level does not match the rules.
        data = self.data(self.dir / "page.html")
        data["levels"][1]["settings"][1] += 1
        with self.assertRaisesRegex(ValueError, "Settings differ from the payload in level 2"):
            web_export.play_check(ROOT / "browser", data)
        data["levels"].pop()
        with self.assertRaisesRegex(ValueError, "Levels differ"):
            web_export.play_check(ROOT / "browser", data)

    def test_issues_say_which_level_they_are_in(self):
        yard = self.root / "levels/yard.pxs"
        yard.write_bytes((test_levels.SAMPLES / "bad-no-goal.pxs").read_bytes())
        found = game_tools.issues(ROOT, pm.Project(self.root), self.dir)
        self.assertTrue(found and {i["level"] for i in found} == {2}, found)
        with self.assertRaisesRegex(ValueError, "Level 2: "):
            web_export.local(ROOT, self.root, self.dir / "bad.html")
        self.assertFalse((self.dir / "bad.html").exists())

    def test_one_scene_stays_as_it_was(self):
        self.write()
        web_export.local(ROOT, self.root, self.dir / "one.html")
        data = self.data(self.dir / "one.html")
        self.assertNotIn("levels", data)
        self.assertEqual(list(data), ["mode", "world", "name", "wasm", "payload", "assets", "placements", "texts", "settings", "light", "backend"])


if __name__ == "__main__":
    unittest.main()
