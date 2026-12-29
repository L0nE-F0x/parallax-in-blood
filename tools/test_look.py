"""One look on the desktop and in Chrome, and a clear view of the player. Needs a GPU and Chrome.

    python3 -B tools/test_look.py -v
"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import character  # noqa: E402
import look_chart as chart  # noqa: E402
import model_kit  # noqa: E402
import starter_games  # noqa: E402

SIZE = (1280, 720)


def posts(folder, light, cover=0):
    def places(level):
        level.put("Post", -1, 0, "Moving", motion="patrol", range=25, angle=90, speed=10)
        level.put("Robot", -7, 6, "Player", role="player")
        level.put("Post", -20, 30, "Goal", role="goal")
        level.put("Post", 20, 30, "Hazard", role="hazard")
    post = [{"shape": "box", "size": [.4, 1.6, .4], "at": [0, .8, 0], "color": "#344553"},
            {"shape": "box", "size": [.45, .12, .45], "at": [0, 1.52, 0], "color": "#e56627"}]
    game = chart.build(folder, {"Post": post, "Robot": chart.KIT}, "Shadow", places, light=light, ground="#a9aaa8",
                       camera="fixed", camera_height=30, camera_distance=40, camera_fov=48)
    game.scene.apply([{"op": "light", "cover": cover}], len(game.slots))
    (folder / "scene.pxs").write_bytes(game.scene.encode())
    return game


class Look(unittest.TestCase):
    def same(self, rows, title):
        far = [r for r in rows if r[3] > chart.LIMIT]
        self.assertFalse(far, f"{title}: these patches differ by more than {chart.LIMIT} of 255\n{chart.table(rows)}")

    def test_every_light(self):
        for light in chart.LIGHTS:
            with self.subTest(light):
                self.same(chart.compare(chart.shoot(light, SIZE), SIZE), light)

    def test_every_ground(self):
        for style in ("tiles", "meadow", "court", "water", "sand", "snow"):
            with self.subTest(style):
                self.same(chart.compare(chart.shoot("day", SIZE, style=style), SIZE), style)

    def test_shadow_tip(self):
        """A low sun must not pull the shadow of a moving post short in either player."""
        # Through the cap's shadow, take the rightmost half-contrast crossing
        # on 18 rows. Average to allow for different shadow map resolutions.
        w, h = SIZE
        for light, top, threshold, expected in (("day", 278, 144, 675), ("dusk", 259, 126, 936)):
            with self.subTest(light):
                tips = {}
                for host, png in chart.shoot(light, SIZE, make=posts).items():
                    data = chart.pm.review.rgb(png, w, h)
                    edge = []
                    for y in range(top, top + 18):
                        red = data[y * w * 3:(y + 1) * w * 3:3]
                        x = next((i for i in range(1160, 530, -1) if red[i] < threshold), None)
                        self.assertIsNotNone(x, f"{host} missing shadow at row {y}")
                        edge.append(x)
                    tips[host] = sum(edge) / len(edge)
                    self.assertAlmostEqual(tips[host], expected, delta=5, msg=f"{host} shadow at tick {chart.TICK}")
                self.assertAlmostEqual(tips["desktop"], tips["browser"], delta=2)

    def test_overcast_edges(self):
        """Clouds soften the shadow without displacing it. Normalise for the drop in contrast."""
        w, h = SIZE
        samples = {"desktop": [], "browser": []}
        for cover in (0, 5, 10):
            for host, png in chart.shoot("dusk", SIZE, make=posts, cover=cover).items():
                data = chart.pm.review.rgb(png, w, h)
                # Count the middle 80% of the transition along a slanted edge.
                edge = []
                for x in range(581, 635):
                    red = data[x * 3::w * 3]
                    dark, lit = red[336], red[390]
                    self.assertGreater(lit - dark, 5, (host, cover, x))
                    profile = [(r - dark) / (lit - dark) for r in red[336:390]]
                    edge.append((sum(.1 < r < .9 for r in profile), sum(r < .5 for r in profile)))
                samples[host].append(tuple(sum(series) / len(edge) for series in zip(*edge)))
        for host, pairs in samples.items():
            with self.subTest(host):
                (clear, partly, full), centres = zip(*pairs)
                self.assertGreater(full, 1.2 * clear, pairs)
                self.assertTrue(clear < partly < full, pairs)
                self.assertLess(max(centres) - min(centres), 1, pairs)

    def test_authored_colours_survive(self):
        """A card in full light is close to the colour its author picked, and white stays white."""
        seen = chart.means(chart.shoot("day", SIZE, hosts=("browser",))["browser"], SIZE)
        self.assertGreater(min(seen["white"]), 235)
        self.assertLess(max(seen["white"]) - min(seen["white"]), 6)
        for a, b in zip(seen["skin card"], (0xf0, 0xc3, 0xa0)):
            self.assertLess(abs(a - b), 12)

    def test_lamps(self):
        """Both draw the lights of objects alike: brighter near by, a fire is red, a beam is blue, and the rest is night."""
        where = chart.pools(SIZE)
        shots = chart.shoot("night", SIZE, make=chart.street)
        rows = chart.compare(shots, SIZE, where)
        self.same(rows, "lamps")
        for host, png in shots.items():
            with self.subTest(host):
                seen = chart.means(png, SIZE, where)
                levels = [sum(seen[name]) for name in ("under the lamp", "3 m away", "5 m away", "dark")]
                self.assertEqual(levels, sorted(levels, reverse=True))
                self.assertGreater(levels[0], 4 * levels[3], seen)
                self.assertGreater(seen["fire"][0], 2 * seen["fire"][2])
                self.assertGreater(seen["beam"][2], 1.2 * seen["beam"][0])
                self.assertLess(max(seen["dark"]), 40)

    def test_beam_in_fog(self):
        """A blue cone is visible above the pool when fog thickens."""
        where = {"in the beam": (972, 277, 1007, 305), "outside": (1070, 237, 1105, 257)}
        for fog in (20, 100):
            shots = chart.shoot("night", SIZE, make=chart.street, fog=fog)
            self.same(chart.compare(shots, SIZE, where), f"beam in {fog}% fog")
            for host, png in shots.items():
                with self.subTest(host=host, fog=fog):
                    seen = chart.means(png, SIZE, where)
                    _, g, b = seen["in the beam"]
                    if fog == 20:
                        self.assertLess(b, 25, seen)
                    else:
                        self.assertGreater(b, g + 20, seen)
                        self.assertGreater(b, seen["outside"][2] + 25, seen)

    def test_rain(self):
        """Wet tiles darken under a lamp but reflect it toward the camera."""
        where = {"lit": chart.pools(SIZE)["under the lamp"], "reflection": (619, 408, 666, 433),
                 "beside": (552, 408, 590, 433)}
        seen = {}
        for rain in (0, 40, 100):
            shots = chart.shoot("night", SIZE, make=chart.street, rain=rain, ground_style="tiles", fog=30)
            self.same(chart.compare(shots, SIZE, where), f"rain {rain}%")
            for host, png in shots.items():
                p = chart.means(png, SIZE, where)
                seen.setdefault(host, []).append((p["lit"][0], p["reflection"][0] - p["beside"][0]))
        for host, samples in seen.items():
            with self.subTest(host=host):
                dry, shower, storm = samples
                self.assertTrue(dry[0] > shower[0] > storm[0], samples)
                self.assertTrue(dry[1] < shower[1] < storm[1], samples)
                self.assertGreater(storm[1] - dry[1], 20, samples)

    def test_the_hero(self):
        """The first thing a player looks at: every colour of it, on both."""
        knight, made = character.make_character(**starter_games.KNIGHT)
        kit, report = model_kit.package("Robot", chart.KIT)
        for name, model in (("robot", chart.toy()), ("kit robot", (kit, report["place"])), ("knight", (knight, model_kit.placement(1.7 * made["height"])))):
            with self.subTest(name):
                tall = model[1]["height"] * model[1]["scale"] / 100
                shots = chart.shoot("day", SIZE, make=lambda folder, light, **more: chart.hidden(folder, "nothing", model, light=light, **more))
                rows = chart.compare(shots, SIZE, chart.body(SIZE, tall))
                self.same(rows, name)
                self.assertGreater(max(rows[0][1]), 90, f"{name} is almost black: {rows}")

    def test_nothing_hides_the_player(self):
        for cover in ("tree", "hedge", "roof"):
            with self.subTest(cover):
                where = chart.windows(cover, SIZE)
                shots = chart.shoot("day", SIZE, make=lambda folder, light, **more: chart.hidden(folder, cover, light=light, **more))
                self.same(chart.compare(shots, SIZE, where), cover)
                for host, png in shots.items():
                    seen = chart.means(png, SIZE, where)
                    r, g, b = seen["player"]
                    self.assertTrue(r > g + 70 and b > g + 40, f"{host}: the player is hidden behind the {cover}: {seen}")
                    r, g, b = seen["cover"]
                    self.assertTrue(max(r, g) > b + 25, f"{host}: the {cover} is missing beside the player: {seen}")


if __name__ == "__main__":
    unittest.main()
