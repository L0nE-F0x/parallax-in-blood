"""Finished games that a new project can start from. Four are small, "valley" and "wide" have a large world.

Each level is a text map or a short list, so an author can read it and change
it. Models come from tools/character.py and tools/model_kit.py. Every game
passes bin/play check, an expert run wins it and an idle run does not
(tools/test_starter_games.py).
"""
from functools import cache
import math

if __package__:
    from . import character, greenery, model_kit, region_world, valley_world
else:
    import character
    import greenery
    import model_kit
    import region_world
    import valley_world


# Only unchanged starter instructions can be replaced by input-specific help.
# Preserve the original text on disk and in keyboard and native play.
CONTROL_HELP = {
    "dash": "Move with the arrow keys or the stick. Press Space to dash.",
    "strike": "Move with the arrow keys or the stick. Hold E to swing, press Space to dash.",
    "jump": "Move with the arrow keys or the stick. Press Space to jump.",
    "steer": "Steer with the arrow keys or the stick. Press Space to jump.",
}


def shape(kind, size, at=(0, 0, 0), color="#ffffff", **more):
    return {"shape": kind, "size": list(size), "at": list(at), "color": color, **more}


def ball(size, at, color, **more):
    return shape("sphere", size, at, color, segments=14, **more)


SPIKES = [
    shape("cylinder", (1.1, .12, 1.1), (0, .06, 0), "#3b4252"),
    shape("cone", (.22, .6, .22), (0, .4, 0), "#c9d3e0", metallic=.7, roughness=.3),
    shape("cone", (.2, .5, .2), (.34, .35, 0), "#c9d3e0", metallic=.7, roughness=.3, around=6)]
FLAG = [
    shape("cylinder", (1.4, .16, 1.4), (0, .08, 0), "#e8eef5", bevel=.05),
    shape("torus", (1.2, .1, 1.2), (0, .18, 0), "#ffc933", glow=.6),
    shape("cylinder", (.08, 1.8, .08), (0, 1.05, 0), "#cdd6e0", metallic=.8, roughness=.3),
    shape("polygon", (.8, .5, .06), (.42, 1.68, 0), "#ff5a5f", points=[[0, 0], [1, .5], [0, 1]])]
STAR = [shape("polygon", (.75, .75, .16), (0, .4, 0), "#ffd23f", glow=.5, points=[
    [.5, 1], [.62, .65], [1, .62], [.7, .4], [.8, 0], [.5, .22], [.2, 0], [.3, .4], [0, .62], [.38, .65]])]
CAMP = [
    shape("cylinder", (.5, .1, .5), (0, .05, 0), "#5b6478", segments=8),
    shape("cylinder", (.1, 1.3, .1), (0, .7, 0), "#8a6a4c", segments=8),
    shape("rounded_box", (.36, .44, .36), (0, 1.35, 0), "#ffd98a", bevel=.06, glow=.8),
    shape("cone", (.56, .26, .56), (0, 1.68, 0), "#3b7dd8", segments=6)]
TREE = [
    shape("cylinder", (.42, 1.2, .42), (0, .6, 0), "#7a5236", top=.7, segments=10),
    ball((1.9, 1.5, 1.9), (0, 1.75, 0), "#3f9e57"), ball((1.3, 1.1, 1.3), (.45, 2.3, .2), "#55b866"),
    ball((1.2, 1, 1.2), (-.5, 2.2, -.2), "#48a95c")]
PINE = [
    shape("cylinder", (.34, .7, .34), (0, .35, 0), "#6d4930", segments=10),
    shape("cone", (1.9, 1.3, 1.9), (0, 1.15, 0), "#2f7d55", segments=9),
    shape("cone", (1.5, 1.2, 1.5), (0, 1.85, 0), "#38905f", segments=9),
    shape("cone", (1, 1, 1), (0, 2.5, 0), "#46a56c", segments=9)]

FOX = {"kind": "quadruped", "name": "Fox", "accessories": ["scarf"], "colors": {"accent": "#2f9fe0"}}
KNIGHT = {"kind": "humanoid", "name": "Knight", "accessories": ["sword", "shield", "cape"],
          "features": {"outfit": "armor", "hair": "ponytail"},
          "colors": {"outfit": "#8fa3bd", "accent": "#ffc53d", "hair": "#c8643c"}}
RABBIT = {"kind": "humanoid", "name": "Rabbit", "accessories": ["scarf"],
          "features": {"ears": "bunny", "outfit": "overalls", "hair": "none", "tail": "stub"},
          "colors": {"main": "#f3e6d8", "outfit": "#3b7dd8", "accent": "#ff7a59"}}
PUPPY = {"kind": "quadruped", "name": "Puppy", "accessories": ["bell"],
         "features": {"ears": "floppy", "tail": "thin", "pattern": "spots"},
         "colors": {"main": "#e9c08a", "second": "#8a5a3a", "accent": "#e8503a"}}
SLIME = {"kind": "blob", "name": "Slime", "mood": "fierce", "features": {"top": "horns", "shape": "round"},
         "colors": {"main": "#9a5be0", "second": "#d9b8ff", "accent": "#ffd45a", "dark": "#4c2a80"}}


class Level:
    """Typed edits, the same ones an author sends. put returns the placement's ID in this batch."""

    def __init__(self, models):
        self.slot = {name: i for i, name in enumerate(models)}
        self.size = {name: place for name, (_, place) in models.items()}
        self.ops, self.count = [], 0

    def put(self, model, x, z, name="", yaw=0, group="", size=1, **component):
        place = self.size[model]
        self.count += 1
        self.ops.append({"op": "add", "slot": self.slot[model], "name": name, "group": group,
                         "x": x, "z": z, "yaw": yaw % 360, "height": place["height"]})
        self.ops.append({"op": "component", "id": -self.count, "role": "scenery",
                         "scale": round(place["scale"] * size), **component})
        return -self.count

    def rule(self, event, action, **fields):
        index = sum(op["op"] == "rule" for op in self.ops)
        self.ops.append({"op": "rule", "index": index, "event": event, "action": action, **fields})

    def finish(self, texts, **settings):
        self.ops.append({"op": "game", **settings})
        self.ops += [{"op": "text", "index": i, "value": text} for i, text in texts.items()]
        return self.ops


def cells(rows, step):
    """Yield (letter, x, z) of a map whose middle is the origin."""
    for r, row in enumerate(rows):
        for c, letter in enumerate(row):
            yield letter, step * c - step * (len(row) - 1) // 2, step * r - step * (len(rows) - 1) // 2


# Collect and escape: a garden maze. # hedge, a acorn, k key, G gate, D den,
# s slime that walks east and west, n one that walks north and south,
# h one that follows, t tree, f flowers.
GARDEN = ("#############",
          "#a..#.D.#..a#",
          "#...#...#...#",
          "#.f.##G##.t.#",
          "#...........#",
          "#.##..s..##.#",
          "#.#a......#.#",
          "#.#..###..#n#",
          "#....#k#..#.#",
          "#..h.#....#.#",
          "##.#...a..#.#",
          "#a.#.t...f..#",
          "#....#P#...a#",
          "#############")


def escape(title):
    level = Level(built("escape"))
    group, step = "Garden", 2
    gate = key = 0
    for letter, x, z in cells(GARDEN, step):
        if letter == "#":
            level.put("Hedge", x, z, group=group + "/Hedges", role="wall")
        elif letter == "a":
            level.put("Acorn", x, z, "Acorn", role="pickup", motion="bob", value=10, lift=3)
        elif letter == "k":
            key = level.put("Key", x, z, "Key", role="key", motion="spin", lift=3)
        elif letter == "G":
            gate = level.put("Gate", x, z, "Gate", role="door")
        elif letter == "D":
            level.put("Den", x, z, "Den", role="goal")
        elif letter in "sn":
            level.put("Slime", x, z, "Slime", 90, role="hazard", motion="patrol", range=60, speed=26,
                      angle=90 if letter == "s" else 0, value=1)
        elif letter == "h":
            level.put("Slime", x, z, "Hungry slime", 90, role="hazard", motion="follow", range=60, speed=24, value=1,
                      tint="#ff9a9a")
        elif letter == "t":
            level.put("Tree", x, z, "Tree", role="wall")
        elif letter == "f":
            level.put("Flowers", x, z, "Flowers", group=group)
        elif letter == "P":
            level.put("Fox", x, z, "Fox", 180, role="player")
    level.ops[next(i for i, op in enumerate(level.ops) if op.get("role") == "key")]["link"] = gate
    level.rule("collected", "say", subject=key, text=6)
    level.rule("all_collected", "say", text=7)
    return level.finish({0: title, 1: "Find every acorn and the key, then slip into the den",
                         2: "Slimes are slow. Dash past them", 3: "Home safe with a full pantry!",
                         4: "The slimes got you. Try another way round!",
                         5: CONTROL_HELP["dash"],
                         6: "The gate is open", 7: "That was the last acorn"},
                        win=["collect", "goal"], speed=58, bound_x=130, bound_z=140, camera="follow",
                        camera_height=135, camera_distance=85, ground="#5d9c59", ground_style="meadow",
                        accent="#ffb02e", sky_top="#4f9be0", sky_horizon="#d9efff", fog=10, music="calm")


def arena(title):
    level = Level(built("arena"))
    level.put("Knight", 0, 3, "Knight", 180, role="player")
    slime = level.put("Slime", 11, 11, "Slime", role="enemy", motion="follow", speed=30, range=400, value=10,
                      flags=["template"])
    brute = level.put("Slime", 9, 11, "Big slime", size=1.7, role="enemy", motion="follow", speed=26, range=400,
                      value=50, health=4, flags=["template"], tint="#ff9f7a")
    bolt = level.put("Bolt", 11, 9, "Bolt", role="shot", flags=["template"])
    for x, z, period, count in ((-9, -9, 30, 3), (9, -9, 34, 3), (0, -10, 40, 3)):
        level.put("Portal", x, z, "Portal", group="Portals", role="spawner", link=slime, period=period, value=count)
    second = [level.put("Portal", x, 9, "South portal", 180, "Portals", role="spawner", link=slime, period=16, value=4,
                        flags=["inactive"]) for x in (-9, 9)]
    boss = level.put("Portal", 0, 10, "Dark portal", 180, "Portals", role="spawner", link=brute, period=20, value=2,
                     flags=["inactive"], tint="#ff8a6a")
    level.put("Tower", -10, 1, "Watch tower", 90, role="turret", link=bolt, motion="track", period=26, range=140,
              health=3, value=20)
    for x, z in ((-5, -4), (5, -4), (-5, 6), (5, 6)):
        level.put("Pillar", x, z, "Pillar", group="Yard", role="wall")
    level.put("Heart", 7, 1, "Heart", role="power", value=1, motion="bob", lift=3, period=150,
              flags=["respawns", "optional"])
    for x in range(-12, 13, 4):
        level.put("Wall", x, -13, group="Yard/Walls")
        if x:
            level.put("Torch", x - 2 * (x > 0) + 2 * (x < 0), -12, group="Yard/Torches")
    for z in range(-11, 13, 4):
        level.put("Wall", -14, z, yaw=90, group="Yard/Walls")
        level.put("Wall", 14, z, yaw=90, group="Yard/Walls")
    level.rule("start", "say", text=6)
    for portal in second:
        level.rule("defeated", "show", count=6, object=portal)
    level.rule("defeated", "say", count=6, text=7)
    level.rule("defeated", "show", count=13, object=boss)
    level.rule("defeated", "say", count=13, text=8)
    return level.finish({0: title, 1: "Defeat every slime that comes through the portals",
                         2: "Swing when they are close, then step back", 3: "The yard is yours!",
                         4: "The slimes took the yard. Stand up and try again!",
                         5: CONTROL_HELP["strike"],
                         6: "Here they come!", 7: "Behind you! Two more portals in the south",
                         8: "Something big is coming"},
                        win=["defeat"], attack="melee", shot_range=22, shot_cooldown=54, health=4, speed=60,
                        bound_x=125, bound_z=115, camera="follow", camera_height=120, camera_distance=100,
                        ground="#6d6478", ground_style="court", accent="#ffc53d", sky_top="#2b2350",
                        sky_horizon="#e08a6a", fog=15, music="tense", light="dusk")


# x, z, height in 0.1 m, what stands on the island. The way up is in this order.
ISLANDS = ((0, 6, 6, "start"), (0, 1, 12, "star"), (4, -3, 20, "star"), (9, -5, 28, "spikes"), (9, -11, 34, "star"),
           (4, -14, 42, "camp"), (-7, -14, 46, "star"), (-11, -10, 54, "spikes"), (-11, -4, 62, "star"),
           (-6, -1, 70, "star"), (0, -5, 80, "flag"))


def climb(title):
    level = Level(built("climb"))
    for i, (x, z, top, what) in enumerate(ISLANDS):
        # The island's top is one metre above its lowest point.
        level.put("Island", x, z, f"Island {i + 1}", 47 * i, "Islands", role="platform", lift=top - 6 if top > 6 else 0)
        if what == "start":
            level.put("Rabbit", x, z, "Rabbit", 180, role="player", lift=top)
        elif what == "star":
            level.put("Star", x, z, "Star", role="pickup", motion="spin", value=10, lift=top + 5)
        elif what == "spikes":
            level.put("Spikes", x + 1, z, "Spikes", size=.8, role="hazard", value=1, lift=top)
            level.put("Star", x - 1, z, "Star", role="pickup", motion="spin", value=10, lift=top + 5)
        elif what == "camp":
            level.put("Camp", x, z, "Camp", role="checkpoint", lift=top)
        elif what == "flag":
            level.put("Flag", x, z, "Flag", role="goal", lift=top)
    # The only way between the camp and the western islands.
    level.put("Raft", 1, -14, "Cloud raft", role="platform", motion="patrol", angle=270, range=40, speed=14, lift=38)
    for i, (x, z, high, size) in enumerate(((-6, 5, 10, 1.4), (12, 2, 24, 1.8), (-14, -16, 30, 2), (15, -15, 50, 1.6),
                                            (-3, -20, 60, 2.2), (6, -8, 5, 1.5))):
        level.put("Cloud", x, z, yaw=60 * i, group="Clouds", size=size, lift=high)
    level.rule("entered", "say", subject=0, count=1, text=6)
    return level.finish({0: title, 1: "Climb the islands and reach the flag", 2: "Wait for the raft, then jump",
                         3: "What a view!", 4: "Down you went. Have another go!",
                         5: CONTROL_HELP["jump"],
                         6: "Camp reached. A fall brings you back here"},
                        win=["goal"], speed=55, jump=19, dash_speed=0, health=5, bound_x=0, bound_z=0, camera="follow",
                        camera_height=95, camera_distance=115, ground_style="none", accent="#ffcf3f",
                        sky_top="#3f8fe8", sky_horizon="#dff2ff", fog=5, music="bright")


# One letter for each of three lanes, every 9 metres. b berry, r rock, l log to jump over.
TRAIL = (".b.", "r..", ".br", "lll", "b..", ".rr", "b.b", "lll", "r.b", ".b.", "rr.", "b.r", "lll", ".b.", "r.r",
         ".b.", "lrl", "b..", "llr", ".r.", "b.b")


def runner(title):
    level = Level(built("runner"))
    level.put("Puppy", 0, 0, "Puppy", 180, role="player")
    models = {"r": ("Rock", "Rock", {"role": "hazard", "value": 1}), "l": ("Log", "Log", {"role": "hazard", "value": 1}),
              "b": ("Berry", "Berries", {"role": "pickup", "value": 5, "motion": "bob", "lift": 3, "flags": ["optional"]})}
    last = 0
    for i, row in enumerate(TRAIL):
        last = -12 - 9 * i
        for lane, letter in enumerate(row):
            if letter in models:
                model, name, component = models[letter]
                level.put(model, 2 * (lane - 1), last, name, 0 if letter != "r" else 70 * (i + lane),
                          "Trail", **component)
    finish = last - 12
    level.put("Arch", 0, finish, "Finish", role="goal")
    side = 128 - level.count
    for i in range(min(side, 44)):
        left = i % 2 * 2 - 1
        z = 6 - i // 2 * (6 - finish + 14) // 22
        level.put("Pine" if i % 5 else "Bush", left * (6 + i * 7 % 4), z, yaw=53 * i, group="Forest",
                  size=.9 + i * 5 % 4 / 8)
    return level.finish({0: title, 1: "Run to the arch at the end of the trail", 2: "Jump the logs, step around the rocks",
                         3: "Good dog! What a run!", 4: "Ouch. Shake it off and run again!",
                         5: CONTROL_HELP["steer"]},
                        control="runner", win=["goal"], speed=72, accel=80, jump=18, dash_speed=0, health=3,
                        bound_x=30, bound_z=-(finish - 10) * 5 + 60, bound_cz=(finish - 4) // 2, camera="follow",
                        camera_height=46, camera_distance=68, camera_fov=54, ground="#8a7a4e", ground_style="meadow",
                        accent="#ff6b5a", sky_top="#5aa6e8", sky_horizon="#ffe9c7", fog=25, music="adventure")


# The large world around the last game: 2048 m wide, seven villages, forest, lakes and the roads between them.
WIDE = {"side": 16, "seed": 11}


def way():
    """The road from the first village to the next: x and z of every metre, and the direction there."""
    land = region_world.Land(**WIDE)
    start, end = land.villages[0][:2], land.villages[2][:2]
    road = next(r for r in land.roads if {r[0], r[-1]} == {start, end})
    road = road if road[0] == start else road[::-1]
    out = []
    for (ax, az), (bx, bz) in zip(road, road[1:]):
        steps = max(1, round(math.hypot(bx - ax, bz - az)))
        out += [(ax + (bx - ax) * k / steps, az + (bz - az) * k / steps, bx - ax, bz - az) for k in range(steps)]
    return out


def walk(ticks=None, play=None):
    """A plan that follows the road. With `play`, which replays a plan and returns its report, it looks where the
    player really is and goes to the flag."""
    points, steps, (x, z) = way(), [], way()[4][:2]
    for goal in [*points[24:-12:20], points[-12]]:
        dx, dz = goal[0] - x, goal[1] - z
        long = math.hypot(dx, dz)
        steps.append({"ticks": max(1, round(long / 8 * 120)), "x": round(dx / long * 100), "z": round(dz / long * 100)})
        x, z = goal[:2]
        if play:
            report = play({"steps": steps})
            x, z = report["at"]["x"] / 10, report["at"]["z"] / 10
            if report["status"] != "playing":
                break
    if ticks:
        kept, left = [], ticks
        for step in steps:
            kept.append({**step, "ticks": min(left, step["ticks"])})
            left -= kept[-1]["ticks"]
            if not left:
                break
        steps = kept
    return {"steps": steps}


def wide(title):
    """Stars show the way along the road, out of the first village and through the forest to the next one."""
    level = Level(built("wide"))
    road = way()

    def at(metres, aside=0):
        x, z, dx, dz = road[metres]
        long = math.hypot(dx, dz)
        return round(x - dz / long * aside), round(z + dx / long * aside)

    level.put("Fox", *at(4), "Fox", 130, role="player")
    level.put("Camp", *at(12, 5), "Village camp", role="checkpoint")
    for i, metres in enumerate(range(24, len(road) - 30, 38)):
        level.put("Star", *at(metres, (0, 2, -2)[i % 3]), f"Star {i + 1}", group="Stars", role="pickup", motion="spin",
                  value=10, lift=4)
    for i, metres in enumerate(range(150, len(road) - 90, 62)):
        level.put("Slime", *at(metres), f"Slime {i + 1}", group="Slimes", role="hazard", motion="patrol", range=70,
                  speed=24 + 2 * i, angle=round(math.degrees(math.atan2(road[metres][3], road[metres][2]))) % 360, value=1)
    level.put("Camp", *at(len(road) // 2, 4), "Forest camp", role="checkpoint")
    level.put("Flag", *at(len(road) - 12), "Flag", role="goal")
    level.rule("start", "say", text=6)
    level.rule("entered", "say", subject=0, count=1, text=7)
    return level.finish({0: title, 1: "Follow the stars to the next village", 2: "Slimes cross the forest road. Dash past them",
                         3: "You found the way! The whole land is yours to explore",
                         4: "The slimes got you. Try again from the camp!",
                         5: CONTROL_HELP["dash"],
                         6: "The road out of the village begins here", 7: "Camp reached. You start here again"},
                        win=["goal"], speed=80, health=4, lives=3, bound_x=0, bound_z=0, camera="follow",
                        camera_height=42, camera_distance=115, camera_fov=50, ground="#5d8f45", ground_style="meadow",
                        accent="#ffc53d", sky_top="#4f9be0", sky_horizon="#d9efff", fog=6, music="adventure")


# The keeper of the beacon, the people of the village and what lives around them.
KEEPER = {"kind": "humanoid", "name": "Keeper", "accessories": ["scarf", "staff"],
          "features": {"ears": "fox", "tail": "fluffy", "outfit": "tunic", "hair": "none"},
          "colors": {"main": "#e8743b", "second": "#fff1dc", "outfit": "#3f7f78", "accent": "#ffc24a", "dark": "#43282c", "hair": "#e8743b"}}
BAKER = {"kind": "humanoid", "name": "Villager", "mood": "calm",
         "features": {"ears": "bunny", "tail": "stub", "outfit": "robe", "hair": "none"},
         "colors": {"main": "#d9c3a5", "second": "#fff6e6", "outfit": "#b5524a", "accent": "#ffe0a0", "dark": "#5a3c30", "hair": "#d9c3a5"}}
FARMER = {"kind": "humanoid", "name": "Villager", "accessories": ["cap"],
          "features": {"ears": "none", "outfit": "overalls", "hair": "bob"},
          "colors": {"outfit": "#4b6aa8", "accent": "#e2b04a", "hair": "#8a5230"}}
HARE = {"kind": "quadruped", "name": "Hare", "mood": "shy", "features": {"ears": "bunny", "tail": "stub", "pattern": "belly"},
        "colors": {"main": "#a98662", "second": "#f2e6d2", "accent": "#a98662", "dark": "#5a4030", "hair": "#a98662"}}
SHADE = {"kind": "blob", "name": "Shade", "mood": "fierce", "features": {"top": "horns", "shape": "drop"},
         "colors": {"main": "#3d3560", "second": "#7a68b8", "accent": "#9fe8ff", "dark": "#1d1830", "eyes": "#bff4ff"}}


def valley(title):
    """Six lights lie on a walk through a valley at sunset. Whoever brings them all to the beacon lights it."""
    plan = valley_world
    level = Level(built("valley"))
    level.put("Keeper", *plan.START, "Keeper", 180, role="player")
    fires = [level.put("Fire", *at, name, group="Fires", role="checkpoint") for at, name in zip(plan.FIRES, ("Fire at the brook", "Fire in the wood"))]
    for fire in fires:
        level.ops.append({"op": "lamp", "id": fire, "colour": "#ff9a3d", "reach": 110, "strength": 150, "height": 60, "flicker": 40})
    for i, (x, z) in enumerate(plan.LIGHTS):
        light = level.put("Light", x, z, f"Light {i + 1}", group="Lights", role="pickup", motion="bob", value=10, lift=6)
        level.ops.append({"op": "lamp", "id": light, "colour": "#ffd27a", "reach": 75, "strength": 130, "height": 50})
    goal = level.put("Beacon", *plan.BEACON, "Beacon", size=1.6, role="goal")
    flame = level.put("Flame", *plan.BEACON, "Beacon flame", size=1.8, lift=94, flags=["inactive"])
    level.ops.append({"op": "lamp", "id": flame, "colour": "#ffb050", "reach": 420, "strength": 400, "height": 50, "flicker": 30})
    # The bridge is one flat platform. Its rails are only seen, and two thin walls beside it keep whoever walks on it dry.
    x, z = plan.BRIDGE
    level.put("Bridge", x, z, "Bridge", role="platform")
    for side in (-2, 2):
        level.put("Rail", x + side, z, "Rail", group="Bridge", role="wall")
    for x, z, turn in ((-9, 154, 60), (10, 151, 300), (-9, 133, 120), (11, 134, 240)):
        lamp = level.put("Lamp", x, z, "Street lamp", turn, "Village")
        level.ops.append({"op": "lamp", "id": lamp, "colour": "#ffc870", "reach": 100, "strength": 110, "height": 86, "front": 14})
    level.put("Well", 3, 144, "Well", group="Village", role="wall")
    level.put("Baker", 7, 166, "Oda", 330, "Village")
    talk = level.put("Fire", 4, 172, "First words", role="zone", radius=90)
    people = [level.put(name, x, z, name, group="Village", flags=["template"]) for name, x, z in (("Baker", -6, 141), ("Farmer", 9, 143))]
    square = level.put("Fire", 1, 146, "Village square", role="zone", radius=150)
    for person, count in zip(people, (3, 3)):
        level.ops.append({"op": "crowd", "index": sum(op["op"] == "crowd" for op in level.ops), "figure": person, "count": count, "mood": "wander", "place": square, "area": 150})
    for i, (x, z) in enumerate(((-21, 96), (34, 84), (46, 4), (20, -70))):
        level.put("Hare", x, z, "Hare", 60 * i, "Animals", motion="wander", range=70, speed=16)
    for i, (x, z) in enumerate(((12, 112), (-12, 72), (24, 14), (48, -40), (-60, 8), (4, 26))):
        level.put("Butterfly", x, z, "Butterfly", 0, "Animals", motion="orbit", range=22 + 5 * (i % 3), speed=14 + 2 * (i % 4), angle=70 * i % 360,
                  lift=9 + 2 * (i % 3), tint=("#ffffff", "#ffd36a", "#9fc2ff")[i % 3])
    # Shades keep to the far side of the brook. Some walk their way, the others hunt.
    for i, (x, z, motion, reach, speed, angle) in enumerate((
            (-26, 0, "patrol", 100, 22, 0), (-46, -18, "chase", 100, 30, 0), (30, -32, "patrol", 120, 24, 60), (56, -86, "chase", 110, 31, 0),
            (4, -84, "patrol", 110, 26, 40), (-20, -138, "chase", 110, 34, 0), (2, -160, "patrol", 130, 28, 0),
            (56, -188, "chase", 110, 34, 0), (32, -216, "patrol", 100, 28, 30))):
        level.put("Shade", x, z, f"Shade {i + 1}", group="Shades", size=1 + .12 * (i % 3), role="enemy", motion=motion, range=reach, speed=speed,
                  health=1 + (i > 4), value=5, **({"angle": angle} if angle else {}))
    level.rule("start", "say", text=6)
    level.rule("entered", "say", subject=talk, text=7)
    level.rule("entered", "say", subject=fires[0], count=1, text=8)
    level.rule("collected", "say", count=3, text=9)
    level.rule("all_collected", "say", text=10)
    level.rule("entered", "show", subject=goal, object=flame)
    level.ops += [
        {"op": "stream", "through": [*map(list, plan.BROOK[:-1]), [*plan.BROOK[-1], 130, 15]], "width": 60, "depth": 11, "level": -2, "flow": 60},
        # Cells of 4 m are enough for a brook that is 6 m wide, and a quarter of the work.
        {"op": "water", "id": -level.count - 1, "part": "basin", "width": 1400, "length": 280, "grid": 40, "level": -2},
        {"op": "atmosphere", "sun_turn": -164, "sun_height": 18, "warmth": 34, "haze": 70, "shafts": 150, "bloom": 115, "saturation": 108},
        {"op": "room", "space": "outside", "echo": 40, "wind": 45, "water": 75, "insects": 60}]
    return level.finish({0: title, 1: "Find the six lights and bring them to the beacon", 2: "Shades hunt in the wood. Swing, then step back",
                         3: "The beacon burns! The whole valley can see it", 4: "The shades put out your light. Start again at the last fire!",
                         5: CONTROL_HELP["strike"],
                         6: "The sun is going down, and the beacon is dark",
                         7: "Oda: Six lights fell into the valley. The first one is by the houses!",
                         8: "The fire at the brook keeps you safe. You start here again",
                         9: "Three lights! The paths lead to the others", 10: "All six! Now up to the beacon on the hill"},
                        win=["collect", "goal"], attack="melee", shot_range=24, shot_cooldown=50, speed=62, jump=12, health=5, lives=3,
                        bound_x=1300, bound_z=2500, bound_cz=-40, camera="third_person", camera_height=15, camera_distance=66, camera_fov=56,
                        camera_lag=8, ground="#6f9f45", ground_style="meadow", accent="#ffc24a", sky_top="#3f7fd0", sky_horizon="#ffd39a", fog=8,
                        music="calm")


# What lies around the first scene of a game with a large world.
LANDS = {"valley": lambda sdk, root: valley_world.surround(sdk, root), "wide": lambda sdk, root: region_world.surround(sdk, root, **WIDE)}

GAMES = {
    "valley": (valley, (
        ("Keeper", KEEPER), ("Baker", BAKER), ("Farmer", FARMER), ("Hare", HARE), ("Shade", SHADE),
        ("Light", [
            ball((.34, .4, .34), (0, .42, 0), "#ffe08a", glow=1), shape("torus", (.5, .07, .5), (0, .2, 0), "#8a5a34"), shape("torus", (.5, .07, .5), (0, .66, 0), "#8a5a34"),
            shape("cylinder", (.05, .46, .05), (.21, .43, 0), "#8a5a34", around=4, segments=6),
            shape("cone", (.5, .22, .5), (0, .8, 0), "#7a4a2c", segments=10), shape("torus", (.18, .04, .18), (0, .96, 0), "#d8b04a", rotate=[90, 0, 0], metallic=.6)]),
        ("Fire", [
            shape("rounded_box", (.34, .24, .26), (.72, .1, 0), "#8d8f92", bevel=.08, around=9),
            shape("cylinder", (.16, 1, .16), (.2, .3, 0), "#6b4a34", rotate=[0, 0, 52], around=5, segments=8),
            shape("cone", (.55, 1, .55), (0, .62, 0), "#ff8a2e", glow=1, segments=9), shape("cone", (.32, .7, .32), (.06, .6, .05), "#ffd95a", glow=1, segments=8)]),
        ("Flame", [
            shape("cone", (1.7, 2.6, 1.7), (0, 1.3, 0), "#ff7a28", glow=1, segments=11), shape("cone", (1.1, 2, 1.1), (.12, 1.15, .1), "#ffd24a", glow=1, segments=9),
            shape("cone", (.6, 1.3, .6), (.62, .75, 0), "#ff9a3a", glow=1, segments=8, around=3)]),
        ("Beacon", [
            shape("cylinder", (6, .3, 6), (0, .15, 0), "#8f8c86", segments=20, bevel=.05), shape("cylinder", (4.8, .3, 4.8), (0, .42, 0), "#9c988f", segments=20, bevel=.05),
            shape("cylinder", (2.9, 4.2, 2.9), (0, 2.5, 0), "#a8a296", top=.72, segments=14), shape("cylinder", (2.5, .34, 2.5), (0, 4.7, 0), "#8f8c86", segments=14, bevel=.05),
            shape("rounded_box", (.4, 1.5, .5), (1.15, 1, 0), "#8f8c86", around=6, bevel=.06),
            shape("cylinder", (.18, 1, .18), (.9, 5.2, 0), "#4a4038", around=4, segments=7),
            shape("cylinder", (2.6, .7, 2.6), (0, 5.75, 0), "#4a4038", segments=16, top=1), shape("torus", (2.8, .16, 2.8), (0, 6.1, 0), "#6a5a4a"),
            shape("cylinder", (.2, 1.7, .2), (.35, 6.1, 0), "#6b4a34", rotate=[0, 0, 62], around=6, segments=7),
            shape("rounded_box", (.9, 1.5, .2), (0, 1.35, 1.32), "#5c3f2d", bevel=.06, rotate=[-6, 0, 0])]),
        ("Bridge", [
            shape("rounded_box", (3.1, .12, .62), (0, .24, z / 100), ("#a07a54", "#94704d", "#aa845c")[n % 3], bevel=.03) for n, z in enumerate(range(-526, 540, 66))]
         + [shape("box", (.24, .2, 11), (1.2, .1, 0), "#6b4a34", mirror="x")]),
        ("Rail", [
            shape("rounded_box", (.2, 1.25, .2), (0, .62, z), "#7a573d", bevel=.05) for z in (-5.2, -2.6, 0, 2.6, 5.2)]
         + [shape("rounded_box", (.16, .14, 10.9), (0, 1.18, 0), "#94704d", bevel=.04), shape("rounded_box", (.1, .1, 10.6), (0, .7, 0), "#8a6847", bevel=.03)]),
        ("Lamp", [
            shape("cylinder", (.16, 2.7, .16), (0, 1.35, 0), "#4d3a2e", segments=9), shape("cylinder", (.44, .2, .44), (0, .1, 0), "#8f8c86", segments=9),
            shape("rounded_box", (.1, .1, .7), (0, 2.6, .25), "#4d3a2e", bevel=.03), shape("rounded_box", (.3, .38, .3), (0, 2.28, .52), "#ffd88a", glow=1, bevel=.05),
            shape("cone", (.46, .2, .46), (0, 2.55, .52), "#4d3a2e", segments=8)]),
        ("Well", [
            shape("rounded_box", (.5, .3, .34), (.88, z, 0), "#9a968e", bevel=.06, around=11, rotate=[0, 0, 0]) for z in (.15, .43, .71)]
         + [shape("cylinder", (1.6, .06, 1.6), (0, .6, 0), "#2f5a68", segments=18, roughness=.1), shape("rounded_box", (.14, 1.7, .14), (.95, 1.5, 0), "#6b4a34", bevel=.03, mirror="x"),
            shape("cylinder", (.12, 1.9, .12), (0, 1.75, 0), "#7a573d", rotate=[0, 0, 90], segments=8), shape("wedge", (2.4, .7, .95), (0, 2.6, .46), "#a8483a"),
            shape("wedge", (2.4, .7, .95), (0, 2.6, -.46), "#a8483a", rotate=[0, 180, 0]), shape("cylinder", (.34, .32, .34), (0, 1.2, 0), "#8a6a4c", segments=10, top=1)]),
        ("Butterfly", [
            shape("polygon", (.26, .3, .012), (.14, .2, 0), "#fff3d8", points=[[0, .3], [.5, 1], [1, .9], [.75, .45], [.9, .1], [.45, 0]], rotate=[-62, 0, 0], mirror="x"),
            shape("capsule", (.04, .24, .04), (0, .2, 0), "#3a2a24", rotate=[90, 0, 0])]))),
    "escape": (escape, (
        ("Fox", FOX), ("Slime", SLIME),
        ("Hedge", [
            shape("rounded_box", (2, 1.15, 2), (0, .6, 0), "#3c8a4a", bevel=.22, roughness=.95),
            ball((.9, .5, .9), (-.45, 1.1, .4), "#4a9c55"), ball((.8, .5, .8), (.5, 1.1, -.35), "#459650"),
            ball((.16, .16, .16), (.55, 1.22, .5), "#ffd1e6"), ball((.14, .14, .14), (-.2, 1.24, -.6), "#fff3b0")]),
        ("Acorn", [
            ball((.46, .56, .46), (0, .3, 0), "#c8813c", roughness=.4),
            shape("sphere", (.56, .3, .56), (0, .5, 0), "#7b4f2c", segments=14),
            shape("cylinder", (.08, .16, .08), (0, .7, 0), "#5c3a20", segments=8)]),
        ("Key", [
            shape("torus", (.5, .12, .5), (0, .75, 0), "#ffcf3f", rotate=[90, 0, 0], metallic=.5, roughness=.3, glow=.25),
            shape("cylinder", (.12, .6, .12), (0, .3, 0), "#ffcf3f", metallic=.5, roughness=.3, glow=.25),
            shape("box", (.24, .1, .1), (.14, .08, 0), "#ffcf3f", metallic=.5, glow=.25),
            shape("box", (.18, .1, .1), (.12, .25, 0), "#ffcf3f", metallic=.5, glow=.25)]),
        ("Gate", [
            shape("box", (.24, 1.5, .3), (.9, .75, 0), "#7a5236", mirror="x"),
            shape("box", (.26, 1.2, .14), (.3, .65, 0), "#b07b4a", mirror="x"),
            shape("box", (.26, 1.1, .14), (.6, .6, 0), "#a06d40", mirror="x"),
            shape("box", (1.7, .14, .2), (0, .95, 0), "#7a5236"), shape("box", (1.7, .14, .2), (0, .35, 0), "#7a5236"),
            ball((.2, .2, .12), (0, .65, .12), "#ffcf3f", metallic=.6)]),
        ("Den", [
            ball((2.2, 1.9, 2), (0, .45, -.2), "#6aa84f"),
            shape("cylinder", (1, .3, 1), (0, .55, .72), "#8a5a34", rotate=[90, 0, 0]),
            shape("cylinder", (.78, .34, .78), (0, .55, .74), "#ffd98a", rotate=[90, 0, 0], glow=.7),
            shape("cylinder", (.24, .6, .24), (.55, 1.45, -.4), "#a9674a"),
            ball((.2, .2, .2), (-.6, 1.12, .3), "#ff8fb8"), ball((.18, .18, .18), (-.3, 1.3, .1), "#fff3b0")]),
        ("Tree", TREE),
        ("Flowers", [
            shape("cylinder", (.05, .4, .05), (.3, .2, 0), "#4a9c55", around=5, segments=6),
            ball((.2, .16, .2), (.3, .44, 0), "#ff8fb8", around=5),
            shape("cylinder", (.05, .55, .05), (0, .27, 0), "#4a9c55", segments=6),
            ball((.26, .2, .26), (0, .58, 0), "#fff3b0")]))),
    "arena": (arena, (
        ("Knight", KNIGHT), ("Slime", SLIME),
        ("Bolt", [ball((.4, .4, .4), (0, .7, 0), "#ff7a4a", glow=.9)]),
        ("Portal", [
            shape("cylinder", (1.8, .2, 1.8), (0, .1, 0), "#4b4360", bevel=.05),
            shape("torus", (1.7, .24, 1.7), (0, 1, 0), "#6e6192", rotate=[90, 0, 0]),
            shape("cylinder", (1.3, .06, 1.3), (0, 1, 0), "#b06bff", rotate=[90, 0, 0], glow=.9)]),
        ("Tower", [
            shape("cylinder", (1.3, .3, 1.3), (0, .15, 0), "#5a5468", segments=8),
            shape("cylinder", (.9, 1.2, .9), (0, .85, 0), "#7d748f", top=.8, segments=8),
            shape("cylinder", (1.1, .24, 1.1), (0, 1.5, 0), "#5a5468", segments=8),
            ball((.62, .62, .62), (0, 1.85, 0), "#ff7a4a", glow=.8),
            shape("cylinder", (.22, .5, .22), (0, 1.5, .5), "#2f2b3a", rotate=[90, 0, 0])]),
        ("Pillar", [
            shape("rounded_box", (1.3, .3, 1.3), (0, .15, 0), "#8a8199"),
            shape("cylinder", (.95, 1.5, .95), (0, 1, 0), "#a79db8", segments=10),
            shape("rounded_box", (1.3, .28, 1.3), (0, 1.85, 0), "#8a8199")]),
        ("Heart", [
            ball((.42, .42, .3), (.15, .6, 0), "#ff4d6d", glow=.4, mirror="x"),
            shape("cone", (.66, .5, .3), (0, .3, 0), "#ff4d6d", rotate=[180, 0, 0], glow=.4)]),
        ("Wall", [
            shape("box", (4, 1.5, .8), (0, .75, 0), "#7d748f"),
            shape("box", (.6, .4, .8), (-1.5, 1.7, 0), "#8a8199"), shape("box", (.6, .4, .8), (-.5, 1.7, 0), "#8a8199"),
            shape("box", (.6, .4, .8), (.5, 1.7, 0), "#8a8199"), shape("box", (.6, .4, .8), (1.5, 1.7, 0), "#8a8199"),
            shape("polygon", (.8, 1.1, .05), (0, .85, .44), "#c23b52", points=[[0, 0], [.5, .25], [1, 0], [1, 1], [0, 1]])]),
        ("Torch", [
            shape("cylinder", (.14, 1.3, .14), (0, .65, 0), "#5c4030", segments=8),
            shape("cylinder", (.34, .2, .34), (0, 1.35, 0), "#3a3444", segments=8, top=1),
            shape("cone", (.3, .5, .3), (0, 1.66, 0), "#ffb545", glow=1)]))),
    "climb": (climb, (
        ("Rabbit", RABBIT),
        ("Island", [
            shape("cone", (2.9, .55, 2.9), (0, .28, 0), "#8a6a4c", rotate=[180, 0, 0], top=.35, segments=9),
            shape("cylinder", (3.1, .3, 3.1), (0, .62, 0), "#5fb35a", bevel=.1, segments=20),
            ball((.3, .18, .3), (1.1, .75, .5), "#7ccf6d", around=5)]),
        ("Raft", [
            shape("rounded_box", (2.6, .3, 2.2), (0, .5, 0), "#c98f54", bevel=.08),
            ball((1.2, .6, 1.2), (.8, .3, .6), "#ffffff", around=4), ball((1.4, .5, 1.4), (0, .28, 0), "#f2f8ff")]),
        ("Star", STAR),
        ("Spikes", SPIKES), ("Flag", FLAG), ("Camp", CAMP),
        ("Cloud", [ball((1.8, .9, 1.2), (0, .5, 0), "#ffffff"), ball((1.2, .8, 1), (.8, .4, .1), "#f5faff"),
                   ball((1.1, .7, .9), (-.85, .38, 0), "#f5faff")]))),
    "runner": (runner, (
        ("Puppy", PUPPY),
        ("Rock", [
            shape("sphere", (1.5, 1.4, 1.3), (0, .55, 0), "#8b8f9c", segments=8, smooth=False),
            shape("sphere", (.8, .7, .7), (.55, .25, .35), "#787c8a", segments=8, smooth=False)]),
        ("Log", [
            shape("cylinder", (.55, 1.9, .55), (0, .28, 0), "#8a5a34", rotate=[0, 0, 90], segments=12),
            shape("cylinder", (.4, 1.94, .4), (0, .28, 0), "#d8a86a", rotate=[0, 0, 90], segments=12)]),
        ("Berry", [ball((.36, .36, .36), (.16, .2, .1), "#e8364f", roughness=.25, around=3),
                   ball((.32, .32, .32), (0, .45, 0), "#ff5a6e", roughness=.25),
                   shape("cone", (.3, .16, .3), (0, .64, 0), "#4a9c55", segments=6)]),
        ("Arch", [
            shape("cylinder", (.5, 3, .5), (3, 1.5, 0), "#c98f54", mirror="x"),
            shape("rounded_box", (7, .9, .4), (0, 3.1, 0), "#e8503a", bevel=.12),
            shape("box", (6.2, .14, .44), (0, 3.1, 0), "#ffe9c7"),
            ball((.7, .7, .7), (3, 3.9, 0), "#ffcf3f", glow=.3, mirror="x")]),
        ("Pine", PINE),
        ("Bush", [ball((1.4, 1, 1.4), (0, .45, 0), "#4f9e57"), ball((.9, .8, .9), (.6, .4, .3), "#5fb35a"),
                  ball((.14, .14, .14), (.3, .85, .5), "#ff8fb8", around=4)]))),
    "wide": (wide, (
        ("Fox", FOX), ("Slime", SLIME), ("Star", STAR), ("Camp", CAMP), ("Flag", FLAG))),
}


@cache
def built(game):
    """Model name to GLB and the placement that shows it at its size. Characters take about a second each."""
    models = {}
    for name, spec in GAMES[game][1]:
        if isinstance(spec, dict):
            data, report = character.make_character(**spec)
            # Characters are authored at half size. The runner's camera is low, so all heroes stay small.
            models[name] = data, model_kit.placement((1.7 if spec["kind"] != "blob" else 1.8) * report["height"])
        elif callable(spec):
            data = spec()
            models[name] = data, model_kit.placement(greenery.tall(data))
        else:
            data, report = model_kit.package(name, spec)
            models[name] = data, report["place"]
    return models


def operations(game, title):
    return GAMES[game][0](title)
