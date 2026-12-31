"""Make the game Hills: the walk between two villages of the template wide, over land with a shape.

    python3 -B tools/hill_game.py NAME

It goes into the projects of Parallax ($PARALLAX_PROJECTS or ~/ParallaxGames) and uses only the public tools of the MCP
server, so it is also an example for them: hills, a level village, a brook in its own way, and one of everything that can act
standing on it. All models are the simple shapes of the template. See WORLD.md, "Land with a shape".
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import parallax_mcp

BROOK = [[-70, -52], [-36, -46], [0, -52], [38, -44], [78, -50]]
FAR = (288, -369)  # the next village

LAND = [
    {"op": "land", "do": "noise", "x": 100, "z": -150, "radius": 480, "height": 9, "size": 110, "seed": 12, "falloff": .25},
    {"op": "land", "do": "raise", "x": -95, "z": -185, "radius": 95, "height": 26},
    {"op": "land", "do": "raise", "x": 150, "z": -40, "radius": 80, "height": 18},
    {"op": "land", "do": "level", "x": 0, "z": 4, "radius": 125, "height": 1.5, "falloff": .4},
    {"op": "land", "do": "level", "x": FAR[0], "z": FAR[1], "radius": 150, "falloff": .4},
    {"op": "land", "do": "smooth", "x": 60, "z": -60, "radius": 130, "size": 14},
    # The brook lies level from side to side and falls 2 m on its way.
    {"op": "land", "do": "slope", "points": [[*BROOK[0], 1], *BROOK[1:-1], [*BROOK[-1], -1]], "width": 26, "falloff": .55},
]
STREAM = {"op": "stream", "through": BROOK, "width": 60, "depth": 11, "level": -2}


def acting():
    """One of each kind that acts, on slopes on purpose. New things are named by -1, -2 and so on."""
    ops, count = [], 0

    def put(x, z, height, slot, role=None, name="", lamp=None, body=None, **fields):
        nonlocal count
        count += 1
        ops.append({"op": "add", "slot": slot, "x": x, "z": z, "height": height, "yaw": 0, "name": name})
        if role:
            ops.append({"op": "component", "id": -count, "role": role, **fields})
        if lamp:
            ops.append({"op": "lamp", "id": -count, "colour": lamp, "reach": 90})
        if body:
            ops.append({"op": "bodies", "id": -count, **body})

    for n in range(4):
        put(24 + 3 * n, -30 - 3 * n, 1, 12, "crate", f"Stone {n + 1}")
    for n in range(4):
        put(-20 - 4 * n, -78 - 5 * n, 1, 12, "scenery", f"Boulder {n + 1}", body={"mass": 40, "friction": 60, "shape": "ball"})
    put(40, -70, 1, 1, "enemy", "Chaser", motion="chase", speed=28, range=150, health=2, tint="#e05a3a")
    put(-30, -66, 1, 1, "enemy", "Walker", motion="patrol", speed=20, range=80, angle=40, health=1)
    put(66, -92, 1, 2, "shot", "Bolt", flags=["template"], scale=40, value=1, tint="#ffd24a")
    put(62, -88, 2, 9, "turret", "Tower", link=-count, range=220, period=20, speed=90, value=1)
    put(30, -84, 1, 2, "pickup", "High star", motion="spin", value=10, lift=6)
    put(-8, -34, 3, 7, "scenery", "Lamp by the brook", lamp="#ffc870")
    put(12, -62, 3, 7, "scenery", "Lamp on the slope", lamp="#ffc870")
    return ops


def make(name, server=None):
    if server is None:
        server = parallax_mcp.Server()
        server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}})

    def call(tool, **args):
        answer = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": "project_" + tool, "arguments": {"project": name, **args}}})["result"]
        if answer.get("isError"):
            raise ValueError(answer["content"][0]["text"])
        return answer["structuredContent"]

    now = call("create", template="wide", world="grid")["revision"]
    # The ground is one undo, and what stands on it another.
    now = call("patch", revision=now, large_world=True, operations=LAND)["revision"]
    now = call("patch", revision=now, operations=[*acting(), STREAM])["revision"]
    return call("check", revision=now)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("name")
    found = make(parser.parse_args().name)
    for row in (*found["issues"], *found["warnings"]):
        print(row["message"])
