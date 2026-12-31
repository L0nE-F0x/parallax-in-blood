"""A shop and a bag in the browser player: written with the agent tools, used in Chrome.

Needs bin/play, bin/player, Node.js, Chrome and Playwright."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_game_mcp as games

HERO, STALL = games.HERO, games.DRONE
# The start lies in a stall. Eight coins buy a potion for three and one map for five.
# Eight more offers make the list longer than a small screen.
TRADE = [
    dict(op="rules_clear"), dict(op="edit", id=HERO, x=0, z=8), dict(op="edit", id=STALL, x=0, z=8, name="Stall"),
    dict(op="component", id=STALL, role="zone", motion="still", radius=30), dict(op="game", time_limit=0),
    dict(op="text", index=37, value="Coins"), dict(op="text", index=41, value="Fox stall"),
    dict(op="text", index=6, value="Potion: heals one heart"), dict(op="text", index=7, value="Old map"),
    dict(op="text", index=8, value="Beg: five points, once"), dict(op="text", index=9, value="Lantern of the northern lighthouse: shines through fog, storm and night"),
    dict(op="rule", index=0, event="start", action="add_a", value=8),
    dict(op="rule", index=1, event="buy_a", subject=STALL, count=3, text=6, action="add_b"),
    dict(op="rule", index=2, event="buy_once_a", subject=STALL, count=5, text=7, action="add_c"),
    dict(op="rule", index=3, event="choose_once", text=8, action="score", value=5),
    dict(op="rule", index=4, event="time", count=6000, action="lose"),
    *(dict(op="rule", index=5+i, event="buy_a", subject=STALL, count=900+i, text=9, action="add_d") for i in range(8))]


# Leave the map untranslated to exercise fallback. Same project on both players.
TRANSLATED = [*TRADE, dict(op="text", index=49, value="English"),
              *(dict(op="text", alternate=True, index=i, value=line) for i, line in {
                  6: "Ramuan: isi satu hati", 8: "Minta: lima poin sekali",
                  9: "Lentera dari mercusuar utara: menerangi kabut, badai dan malam",
                  37: "Koin", 41: "Kios rubah", 42: "Tas", 43: "Tutup", 44: "Dipilih",
                  45: "Terjual", 47: "Kurang # lagi", 49: "Indonesia"}.items())]


# The same trigger also offers a route. There is no price, even with goods
# in the bag. The choice ends the interaction by hiding its zone.
ROUTES = [*TRADE[:5],
          dict(op="text", index=6, value="Take the boat: Cross the bay"),
          dict(op="text", index=7, value="Follow the trail: Stay on land"),
          dict(op="text", index=49, value="English"),
          dict(op="text", index=49, alternate=True, value="Indonesia"),
          dict(op="text", index=41, alternate=True, value="Pilih jalan"),
          dict(op="text", index=43, alternate=True, value="Tutup"),
          dict(op="text", index=6, alternate=True, value="Naik perahu: Seberangi teluk"),
          dict(op="text", index=7, alternate=True, value="Ikuti jalan: Lewat darat"),
          dict(op="rule", index=0, event="start", action="add_a", value=8),
          dict(op="rule", index=1, event="choose_once", subject=STALL, text=6, action="phase", value=1),
          dict(op="rule", index=2, event="choose_once", subject=STALL, text=7, action="phase", value=2),
          dict(op="rule", index=3, event="phase", subject=1, action="score", value=10),
          dict(op="rule", index=4, event="phase", subject=2, action="score", value=20),
          dict(op="rule", index=5, event="phase", subject=1, action="hide", object=STALL),
          dict(op="rule", index=6, event="phase", subject=2, action="hide", object=STALL),
          dict(op="rule", index=7, event="time", count=6000, action="lose")]


# A game with no choices or bag should be understandable before the first move.
WORDS = [dict(op="text", index=0, value="Garden"), dict(op="text", index=1, value="Find the fruit"),
         dict(op="text", index=49, value="English"), dict(op="text", index=0, value="Kebun", alternate=True),
         dict(op="text", index=1, value="Cari buah", alternate=True),
         dict(op="text", index=49, value="Indonesia", alternate=True),
         # Four hits, one every second or so, to be seen in the captions.
         *(dict(op="rule", index=i, event="time", count=30*(i+1), action="damage", value=1) for i in range(4)), dict(op="game", health=9),
         # Some words of the menus, by their names: the rest stays English.
         *(dict(op="text", index=100+2*games.game_scene.tables().menu_words.index(name), value=value, alternate=True) for name, value in dict(
             start="Mulai", how_to_play="Cara main", paused="Jeda", resume="Lanjut", restart="Ulangi", main_menu="Menu utama", controls="Kendali",
             press_key="Tekan tombol", captions="Teks suara", on="Aktif", off="Mati", standard_keys="Tombol biasa", done="Selesai",
             forward="Maju", collected="Terkumpul", heard_hit="Kena", score="Skor").items())]


def make_project(test, operations):
    """Create the same editable project used for the browser checks."""
    case = games.DesktopTests()
    test.addCleanup(case.doCleanups)
    case.setUp()
    case.call("patch", revision=case.base["revision"], operations=operations)
    return case.library / "test"


CODE = """namespace game

@derive(bind.Pack)
pub struct Game { pub potions:i32 = 0 }

pub fn tick(mut w:play.World,mut g:Game,keys:play.Keys) {
    w.step(keys)
    if keys.pick==1 && w.happened(play.EVENT_BUY,0) { g.potions+=1; w.add_score(7) }
}
"""


@unittest.skipUnless(os.environ.get("PARALLAX_CHROME") and os.environ.get("PARALLAX_PLAYWRIGHT"), "Needs Chrome and Playwright")
class InThePage(unittest.TestCase):
    setUp, call = games.DesktopTests.setUp, games.DesktopTests.call

    def test_buying_with_keys_a_gamepad_and_touch(self):
        self.buy()

    def test_a_game_with_its_own_code_has_the_same_shop(self):
        """The code sees what was picked and gives seven points for a potion."""
        with tempfile.TemporaryDirectory() as data, patch.dict(os.environ, XDG_DATA_HOME=data):
            made = self.call("code", action="write", files=[dict(name="game.blood", text=CODE)])
            self.assertTrue(made["ok"], made)
            self.assertTrue(self.call("code", action="build", code=made["code"])["built"])
            self.base = self.call("inspect")
            self.buy(7)

    def test_language_size_and_pause_keep_the_choice(self):
        self.buy(mode="language")

    def test_choosing_a_route_has_no_prices_and_leaves_the_menu(self):
        self.buy(mode="route")

    def test_language_on_the_title_and_pause_without_any_choices(self):
        self.buy(mode="words")

    def buy(self, bonus=0, mode=""):
        operations = {"": TRADE, "language": TRANSLATED, "route": ROUTES, "words": WORDS}[mode]
        done = self.call("patch", revision=self.base["revision"], operations=operations)
        made = self.call("export", revision=done["revision"], target="browser")
        with tempfile.TemporaryDirectory() as out:
            out = os.environ.get("PARALLAX_PICTURES", out)
            run = subprocess.run(["node", games.SDK / "browser/play/checks/shop.cjs", self.library / made["player"], out, str(bonus), mode],
                                 capture_output=True, text=True, timeout=200)
        self.assertEqual(run.returncode, 0, run.stdout[-500:] + run.stderr[-2500:])


if __name__ == "__main__":
    unittest.main()
