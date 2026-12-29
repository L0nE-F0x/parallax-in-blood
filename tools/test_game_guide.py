"""Every pattern in GAMECODE.md is built, and played in a small scene where it does what it says."""
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_code

SDK = game_code.ROOT
PICKUP, ENEMY, DOOR, CRATE, ZONE = 2, 5, 7, 14, 15
TEMPLATE = 16
# The settings of play/samples/minimal.pxs, with more room to walk.
SETTINGS = [0, 55, 60, 180, 22, 30, 0, 250, 0, 0, 160, 120, 30, 1, 3, 150, 1, 0, 0, 1, 0, 400, 400, 0, 0, 0, 0, 180, 120, 0, 46, 10,
            2832970, 0, 3530960, 1714773, 9417944, 20, 0, 100, 0, 0, 0, 0, 0, 0, 0, 0]
# What a test needs to play: the same steps as gamerun, with keys that stay for n ticks.
PLAYER = """namespace game

priv fn opened() -> play.World {
    let b=std.bytes.Bytes.new()
    for n in [%s] { b.push_u32_le(n.to_u32()) }
    let w=play.World.new()
    assert w.start(b.view_of(),4)
    w
}

priv fn go(mut w:play.World,mut g:Game,n:u32,x:i32,z:i32,buttons:u32) {
    for _ in 0u32..n {
        if !w.open_tick() { return }
        let keys=w.keys(x,z,buttons)
        tick(mut w,mut g,keys)
        w.close_tick()
    }
}

test "the pattern does what it says" {
    let w=opened()
    let g=Game {}
%s
}
"""


def words(things, **settings):
    """A payload: things are (role, x, z, {column: value}), the player is 1 and the others count on from 2."""
    names = {"speed": 1, "dash": 3, "jump": 6, "attack": 8, "health": 14, "win": 19}
    chosen = list(SETTINGS)
    for name, value in settings.items():
        chosen[names[name]] = value
    items, parts = [], []
    # A pickup far away, so that every scene can be won.
    for i, (role, x, z, more) in enumerate([(1, 0, 0, {}), *things, (PICKUP, 18, 18, {})], 1):
        i = more.get("id", i)
        items += [x, z, 2 if role == 1 else 1, 0, 0, i]
        columns = [i, role, *[0] * 10, 100, 0, -1]
        for k, value in more.items():
            if k != "id":
                columns[{"link": 3, "radius": 4, "value": 9, "health": 10, "flags": 11}[k]] = value
        parts += columns
    order = sorted(range(n := len(things) + 2), key=lambda k: items[6 * k + 5])     # as every scene file
    items = [v for i in order for v in items[6 * i:6 * i + 6]]
    parts = [v for i in order for v in parts[15 * i:15 * i + 15]]
    return [0x31475850, 1, n, n, 0, 1, *chosen, 5000, 5000, *items, *parts]


# Pattern: its scene and what has to hold.
PROOF = {
    1: (words([]), """
    go(mut w,mut g,120,0,-100,0)
    assert w.tick()==120 && w.player().z< -4.0"""),
    2: (words([(ENEMY, 0, -2, {}), (ENEMY, 2, 0, {}), (ENEMY, -2, 0, {}), (ENEMY, 12, 0, {})], health=5, attack=3), """
    assert w.hurt(1,2,0)
    let row=0i32
    for _ in 0i32..4 {
        row=std.num.max(row,g.row)
        go(mut w,mut g,1,0,0,play.ACTION)
        go(mut w,mut g,59,0,0,0)
    }
    assert w.things(play.ENEMY).len()==1 && row>0 && g.row==0 && w.player().health==4 && w.state().score==50"""),
    3: (words([], speed=30), """
    let dashes=0i32
    for _ in 0i32..4 {
        go(mut w,mut g,1,100,0,play.DASH)
        if w.happened(play.EVENT_DASH,0) { dashes+=1 }
        go(mut w,mut g,59,100,0,0)
    }
    assert dashes==3
    go(mut w,mut g,480,0,0,0)
    assert g.breath>0.9
    go(mut w,mut g,1,-100,0,play.DASH)
    assert w.happened(play.EVENT_DASH,0)"""),
    4: (words([(ENEMY, 18, -18, {"id": 9, "flags": TEMPLATE})], health=90), """
    go(mut w,mut g,1199,0,0,0)
    assert w.things(play.ENEMY).len()==0
    go(mut w,mut g,2,0,0,0)
    let first=w.things(play.ENEMY)
    assert first.len()==2 && first[0].template==9 && play.metres(first[0],w.player())>7.0 && play.metres(first[0],first[1])>0.1
    go(mut w,mut g,1200,0,0,0)
    assert w.things(play.ENEMY).len()==5"""),
    5: (words([(ENEMY, 9, 9, {})], health=90), """
    let left=9.0
    let right= -9.0
    for _ in 0i32..720 {
        go(mut w,mut g,1,0,0,0)
        let t=w.thing(2) ?? { assert false; return }
        assert (t.y-1.5).abs()<0.01 && t.z.abs()<=3.01
        left=std.num.min(left,t.x)
        right=std.num.max(right,t.x)
    }
    assert left< -5.9 && right>5.9"""),
    6: (words([(ENEMY, 8, 1, {}), (ENEMY, 9, 2, {}), (ENEMY, 9, 0, {}), (ENEMY, 8, 3, {}), (ENEMY, 7, 2, {})], health=99), """
    go(mut w,mut g,600,0,0,0)
    let turns=Map<i32,i32>.new()
    let even=0i32
    let wide=0i32
    let far=0i32
    for _ in 0i32..3600 {
        go(mut w,mut g,1,0,0,0)
        let _=turns.insert(g.hunter,1)
        let me=w.player()
        // Those who wait keep the distance and leave no side free.
        let widest=0.0
        let near=0i32
        for t in w.things(play.ENEMY) {
            let gap=360.0
            for o in w.things(play.ENEMY) {
                let on=play.angle(o.x-me.x,o.z-me.z)-play.angle(t.x-me.x,t.z-me.z)
                if o.id!=t.id { gap=std.num.min(gap,if on<0.0 { on+360.0 } else { on }) }
            }
            widest=std.num.max(widest,gap)
            if t.id!=g.hunter && (play.metres(t,me)-RING).abs()<0.6 { near+=1 }
        }
        if widest<150.0 { wide+=1 }
        if near>=3 { far+=1 }
        if widest<150.0 && near>=3 { even+=1 }
    }
    assert turns.len()==5
    assert wide>3000
    assert far>3000
    assert even>2800
    assert w.player().health<95 && w.state().status==play.PLAYING"""),
    7: (words([(CRATE, 0, 9, {}), (CRATE, 0, -9, {})], jump=20), """
    let high=0.0
    for _ in 0i32..46 { go(mut w,mut g,1,0,0,play.JUMP); high=std.num.max(high,w.player().y) }
    go(mut w,mut g,1,0,0,0)
    go(mut w,mut g,1,0,0,play.JUMP)
    let twice=0.0
    for _ in 0i32..40 { go(mut w,mut g,1,0,0,0); twice=std.num.max(twice,w.player().y) }
    assert high>1.5 && high<2.2 && twice>high+0.8
    go(mut w,mut g,300,0,0,0)
    go(mut w,mut g,40,0,-100,0)
    let crate=w.thing(3) ?? { assert false; return }
    assert crate_ahead(w,w.player())==3 && play.metres(w.player(),crate)>6.0
    go(mut w,mut g,1,0,0,play.ACTION)
    assert g.hook==3
    go(mut w,mut g,100,0,0,play.ACTION)
    assert play.metres(w.player(),crate)<2.0 && g.hook==3"""),
    8: (words([(PICKUP, 0, -2, {"value": 1}), (PICKUP, 0, -3, {"value": 1}), (PICKUP, 0, -4, {"value": 2}),
               (ZONE, 0, -6, {}), (DOOR, 6, -6, {})]), """
    go(mut w,mut g,20,0,0,play.ACTION)
    go(mut w,mut g,1,0,0,0)
    assert g.bag.len()==0
    let opened=false
    for _ in 0i32..130 { go(mut w,mut g,1,0,-100,0) }
    assert count(g,WOOD)==2 && count(g,STONE)==1 && play.metres(w.player(),w.thing(5) ?? play.Thing {})<2.0
    go(mut w,mut g,1,0,0,play.ACTION)
    opened=w.happened(play.EVENT_OPEN,6)
    assert opened && count(g,AXE)==1 && count(g,WOOD)==0 && count(g,STONE)==0"""),
    9: (words([(ZONE, 6, 0, {}), (ZONE, -6, 0, {}), (ZONE, 0, -3, {})]), """
    begin(mut w,mut g,1)
    assert w.get(play.PLAYER_SPEED)==45
    go(mut w,mut g,700,0,0,0)
    assert g.held==0 && w.state().status==play.PLAYING
    go(mut w,mut g,80,0,-100,0)
    go(mut w,mut g,500,0,0,0)
    assert w.state().status==play.PLAYING && g.held>400
    go(mut w,mut g,200,0,0,0)
    assert w.state().status==play.WON"""),
    10: (words([(ENEMY, 9, 9, {}), (ENEMY, 9, 9, {}), (ENEMY, 9, 9, {}), (ENEMY, -9, 9, {})]), """
    go(mut w,mut g,1,0,0,0)
    assert g.crowded==3"""),
}


class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(tempfile.mkdtemp(prefix="px-guide-"))
        cls.addClassCleanup(shutil.rmtree, cls.root)
        cls.cache = Path(os.environ.get("PX_CODE_CACHE") or cls.root / "cache")
        text = (SDK / "GAMECODE.md").read_text()
        cls.patterns = {int(n): code for n, code in re.findall(r"^\*\*(\d+)\. .*?^```blood\n(.*?)^```", text, re.M | re.S)}

    def test_every_pattern_does_what_it_says(self):
        self.assertEqual(sorted(self.patterns), sorted(PROOF))
        self.assertGreaterEqual(len(PROOF), 10)
        only = [int(n) for n in os.environ.get("PATTERNS", "").split()]
        with game_code.Workshop(self.cache) as shop:
            for n, (scene, proof) in PROOF.items():
                if only and n not in only:
                    continue
                with self.subTest(pattern=n):
                    folder = Path(tempfile.mkdtemp(dir=self.root))
                    (folder / "game").mkdir()
                    (folder / "game/game.blood").write_text(self.patterns[n])
                    # Alone first: a pattern must not need anything from the test.
                    self.assertEqual(game_code.check_in(shop, SDK, game_code.sources(folder)), [])
                    (folder / "game/proof.blood").write_text(PLAYER % (",".join(f"{v}i32" for v in scene), proof.strip("\n")))
                    files = game_code.sources(folder)
                    self.assertEqual(game_code.check_in(shop, SDK, files), [])
                    passed, errors = game_code.tests_in(shop, files)
                    self.assertEqual(errors, [])
                    self.assertGreaterEqual(passed, 1)


if __name__ == "__main__":
    unittest.main()
