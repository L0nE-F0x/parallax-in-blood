"""project_replay with close_up: both players show the same part of somebody from close by, and the game does not notice.

Needs what tools/test_acting.py needs.
"""
import base64
import io
import os
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import project_mcp as project
import test_acting
from test_bodies import Yard, box, tool

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:
    Image = None

Base = type("Base", (test_acting.Acting,), {name: None for name in dir(test_acting.Acting) if name.startswith("test_")})


class CloseUp(Base):
    def look(self, moment="470", **close):
        report, image = self.pictures(moment, host="both", close_up=close)
        self.assertTrue(report["digests_match"], report.get("mismatches"))
        self.assertEqual([frame.get("close_up") for frame in report["frames"]], [True, True])
        keep = os.environ.get("CLOSE_UP_PICTURES")
        if keep:
            Path(keep, f"{moment}-{close.get('part', 'body')}-{close.get('turn', 25)}.png").write_bytes(image)
        return {frame["digest"] for frame in report["frames"]}

    def pictures(self, moment, **options):
        """The report and the picture as an agent gets them."""
        result = self.server.handle(tool("replay", project="Yard", revision=project.Project(self.root).revision,
                                         plan={"steps": [{"ticks": 2100}]}, moments=[moment], **options))["result"]
        if result.get("isError"):
            raise ValueError(result["content"][0]["text"])
        return result["structuredContent"], next((base64.b64decode(c["data"]) for c in result["content"] if c["type"] == "image"), b"")

    def test_a_face_and_hands_from_close_by(self):
        names = self.scene().ids
        ids = dict(zip(names, [p["id"] for p in project.Project(self.root).scene.instances][-len(names):]))
        plain, _ = self.pictures("470", host="native")
        for part in ("body", "face", "hands", "feet"):
            self.assertEqual(self.look(id=ids["tall"], part=part), {plain["frames"][0]["digest"]}, "A picture changed the game.")
        # A thing has no face, but a height. And somebody who lies has theirs near the ground.
        self.look(id=ids["table"], part="body", turn=-40, lift=30, distance_cm=250)
        self.look("1800", id=ids["tall"], part="face", lift=40)

    def test_what_is_not_there_is_refused(self):
        self.scene()
        with self.assertRaisesRegex(ValueError, "placement 999 is not in this game"):
            self.pictures("470", host="native", close_up={"id": 999})

    def near(self, host, moment, plan=None, **options):
        """One large picture from close by, and what the report says of it."""
        result = self.server.handle(tool("replay", project="Yard", revision=project.Project(self.root).revision, host=host, size="960x540",
                                         plan=plan or {"steps": [{"ticks": 600}]}, moments=[moment], **options))["result"]
        self.assertFalse(result.get("isError"), result["content"][0].get("text", "")[:600])
        data = base64.b64decode(next(c["data"] for c in result["content"] if c["type"] == "image"))
        picture = Image.open(io.BytesIO(data)).convert("RGB")
        keep = os.environ.get("CLOSE_UP_PICTURES")
        if keep:
            picture.save(Path(keep, f"{self._testMethodName}-{host}-{moment}-{len(list(Path(keep).iterdir()))}.png"))
        return picture, result["structuredContent"]["frames"][0].get("close_up")

    def differ(self, a, b):
        """The share of pixels that anybody can tell apart."""
        lanes = ImageChops.difference(a, b).split()
        most = ImageChops.lighter(ImageChops.lighter(lanes[0], lanes[1]), lanes[2])
        return sum(most.histogram()[24:]) / (a.width * a.height)

    def share(self, picture, wanted):
        raw = picture.tobytes()
        return sum(1 for at in range(0, len(raw), 3) if wanted(*raw[at:at + 3])) / (len(raw) // 3)

    def yard(self, *models, camera="follow", **game):
        """A place with nobody but the player, 9 m away."""
        self.call("model", models=[*models])
        slots = {Path(a["model"]).name.split(".")[0].split("_")[0].lower(): a["slot"] for a in self.call("inspect")["assets"]}
        y = Yard(slots)
        y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
        y.ops += [dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0, camera=camera, control="walk", music="none", **game),
                  dict(op="edit", id=1, x=9, z=9, yaw=0, height=2)]
        return y

    def put(self, y):
        self.call("patch", operations=y.ops)
        rows = [p["id"] for p in project.Project(self.root).scene.instances]
        return dict(zip(y.ids, rows[-len(y.ids):]))

    @unittest.skipUnless(Image and os.getenv("PARALLAX_MCP_GL_TEST") == "1", "Needs Pillow, Chrome and PARALLAX_MCP_GL_TEST=1")
    def test_only_the_near_strip_casts_red_light_on_the_panel(self):
        # Two lit strips over a grey panel. The left one almost touches it.
        # The right one floats 29 cm clear, beyond the search in this close-up.
        y = self.yard(dict(name="Panel", parts=[
            dict(shape="box", size=[2, 1, .02], color="#c0c0c0"),
            dict(shape="box", size=[.04, 1, .2], at=[.21, 0, .4], color="#ff1410", glow=.85),
            dict(shape="box", size=[.04, 1, .08], at=[-.22, 0, .06], color="#ff1410", glow=.85),
        ]), camera="first_person", camera_fov=50)
        y.add("panel", "panel", 0, 0, 1, role="scenery")
        shot = dict(id=self.put(y)["panel"], turn=0, lift=0, distance_cm=85)
        report, data = self.pictures("300", host="browser", size="960x540", backend="webgpu", close_up=shot)
        frame = report["frames"][0]
        self.assertTrue(report["digests_match"])
        self.assertTrue(frame["close_up"])
        if frame["renderer"]["backend"] != "webgpu":
            self.skipTest("WebGPU unavailable on this device")
        panel = Image.open(io.BytesIO(data)).convert("RGB")

        # Compare red minus green on the panel. With glow alone the near
        # patch measures 22 steps. With bounce it measures 37. The distant
        # patch used to jump to 31 and now measures 7.
        def red(x):
            r, g, _ = ImageStat.Stat(panel.crop((x, 80, x + 20, 240))).mean
            return r - g

        self.assertLess(red(560), 15, "The distant strip leaves a red band on the panel")
        self.assertGreater(red(340), 30, "The near strip no longer bounces red light")

    @unittest.skipUnless(Image, "Needs Pillow")
    def test_who_stands_behind_it_opens_nothing(self):
        y = self.yard(box("Sign", [1, 1, .2], "#d01818"))
        y.add("sign", "sign", 0, 0, 2, role="scenery")
        ids = self.put(y)
        red = lambda r, g, b: r > 60 and r > 2 * g and r > 2 * b
        look = lambda: [self.share(self.near(host, "300", close_up=dict(id=ids["sign"], turn=0, lift=0))[0], red) for host in ("native", "browser")]
        whole = look()
        self.call("patch", operations=[dict(op="edit", id=1, x=0, z=-2)])
        for host, was, seen in zip(("native", "browser"), whole, look()):
            with self.subTest(host):
                self.assertGreater(was, .05)
                self.assertGreater(seen, .97 * was, "The player behind it cuts it open")

    @unittest.skipUnless(Image, "Needs Pillow")
    def test_every_level_has_its_own_size_for_an_id(self):
        y = self.yard(box("Sign", [1, 1, .2], "#d01818"))
        y.add("sign", "sign", 0, 0, 2, role="scenery")
        y.ops.append(dict(op="rule", index=0, event="time", count=10, action="win"))
        ids = self.put(y)
        self.call("level", action="copy", level=1, name="Second")
        self.call("patch", level=1, operations=[dict(op="component", id=ids["sign"], role="scenery", scale=10)])
        way = {"levels": [{"steps": [{"ticks": 600}]}, {"steps": [{"ticks": 600}]}]}
        for host in ("native", "browser"):
            with self.subTest(host):
                usual, seen = self.near(host, "2-60", way, close_up=dict(id=ids["sign"]))
                told, _ = self.near(host, "2-60", way, close_up=dict(id=ids["sign"], distance_cm=480))
                self.assertTrue(seen)
                self.assertLess(self.differ(usual, told), .001)

    @unittest.skipUnless(Image, "Needs Pillow")
    def test_what_is_gone_leaves_the_picture_of_the_game(self):
        """Out of the eyes of the player, whose own head is not in the way."""
        y = self.yard(box("Sign", [1, 1, .2], "#d01818"), camera="first_person")
        y.add("sign", "sign", 0, 0, 2, role="scenery")
        y.ops.append(dict(op="rule", index=0, event="time", count=10, action="hide", object=y.ids["sign"]))
        ids = self.put(y)
        for host in ("native", "browser"):
            with self.subTest(host):
                plain, _ = self.near(host, "300")
                away, seen = self.near(host, "300", close_up=dict(id=ids["sign"]))
                self.assertIs(seen, False)
                self.assertLess(self.differ(plain, away), .0002)

    @unittest.skipUnless(Image, "Needs Pillow")
    def test_the_player_is_seen_from_in_front_at_the_title(self):
        """The title turns them to its camera, whichever way the scene has them."""
        y = self.yard({"name": "Janus", "parts": [{"shape": "box", "size": [.6, 1, .2], "at": [0, 0, .1], "color": "#d01818"},
                                                  {"shape": "box", "size": [.6, 1, .2], "at": [0, 0, -.1], "color": "#18c028"}]})
        y.ops.append(dict(op="edit", id=1, x=0, z=0, slot=y.slots["janus"]))
        self.call("patch", operations=y.ops)
        for yaw in (0, 180):
            if yaw:
                self.call("patch", operations=[dict(op="edit", id=1, yaw=yaw)])
            for host in ("native", "browser"):
                with self.subTest(host, yaw=yaw):
                    picture, seen = self.near(host, "title", close_up=dict(id=1, turn=0))
                    self.assertTrue(seen)
                    front, back = self.share(picture, lambda r, g, b: r > 60 and r > 2 * g), self.share(picture, lambda r, g, b: g > 60 and g > 2 * r)
                    self.assertGreater(front, .05)
                    self.assertGreater(front, 5 * back)

    @unittest.skipUnless(Image, "Needs Pillow")
    def test_people_without_a_component_act_too(self):
        class Plain(Yard):
            def add(self, key, model, x, z, height=1, **component):
                super().add(key, model, x, z, height, **component)
                if key in ("tall", "small"):
                    self.ops.pop()
        with unittest.mock.patch.object(test_acting, "Yard", Plain):
            names = self.scene().ids
        ids = dict(zip(names, [p["id"] for p in project.Project(self.root).scene.instances][-len(names):]))
        shot = dict(id=ids["tall"], part="hands", turn=40)
        bare = self.near("native", "470", close_up=shot)[0]
        self.call("patch", operations=[dict(op="component", id=ids[k], role="scenery") for k in ("tall", "small")])
        self.assertLess(self.differ(bare, self.near("native", "470", close_up=shot)[0]), .001)

    @unittest.skipUnless(Image, "Needs Pillow")
    def test_nothing_glows_under_what_somebody_carries(self):
        names = self.scene().ids
        ids = dict(zip(names, [p["id"] for p in project.Project(self.root).scene.instances][-len(names):]))
        shot = dict(id=ids["tall"], part="feet", turn=0, lift=30, distance_cm=300)
        # The floor before their feet. A larger thing in their hands may look otherwise.
        look = lambda: [self.near(host, "300", close_up=shot)[0].crop((300, 400, 420, 460)) for host in ("native", "browser")]
        plain = look()
        self.call("patch", operations=[dict(op="component", id=ids["basket"], role="key", scale=22)])
        for host, was, seen in zip(("native", "browser"), plain, look()):
            with self.subTest(host):
                self.assertLess(self.differ(was, seen), .001)

    def test_only_a_player_knows_how_large_it_is(self):
        self.scene()
        now = project.Project(self.root)
        ident = now.scene.instances[-1]["id"]
        self.assertEqual(game_tools.close_row(now, dict(id=ident)), [ident, 0, 25, 8, 0])
        self.assertEqual(game_tools.close_row(now, dict(id=ident, part="feet", distance_cm=90)), [ident, 3, 25, 8, 90])


if __name__ == "__main__":
    unittest.main()
