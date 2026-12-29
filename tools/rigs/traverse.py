"""Original survey suits traversing three unequal risers and backing down.

python3 -IB tools/rigs/traverse.py NEW_DIRECTORY
Use bin/character pin with route.json for Copper. Retarget the result to
Tern-idle.glb with transfer.json and pin the copy again. Only Blood places
legs on the treads and creates the trajectories between footholds.
"""
import json
from math import pi, sin
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from character_mesh import MATTE, linear, pack_glb, smooth
from rigs.step import make_suit

TICKS = 720
RUN, FRONT = .35, .235
TOPS = (0, .08, .19, .26)


def route():
    contacts = []
    for foot, chain, holds in (
        (.108, [6, 8, 10], [(0, 32, 0), (88, 184, 1), (240, 480, 3), (536, 632, 1), (688, 720, 0)]),
        (-.108, [7, 9, 11], [(0, 108, 0), (164, 260, 2), (316, 404, 3), (460, 556, 2), (612, 720, 0)]),
    ):
        for start, end, level in holds:
            z = level * RUN
            c = dict(chain=chain, start=start, end=end, target=[foot, .088 + TOPS[level], z],
                     pole=[foot * 1.15, .54, z + 1.5], bend_deg=[3, 136])
            if end < TICKS:
                c["swing_m"] = .074
            contacts.append(c)
    return dict(schema=1, clip=1, contacts=contacts)


def body(u):
    t = TICKS * min(u, 1 - u)
    # Overlap weight transfers to keep some forward momentum during
    # double support. Shift away from each leg before lifting it.
    transfer = [smooth((t - 10 - 76*i) / 100) for i in range(4)]
    walk = smooth((t - 4) / 32) * smooth((346 - t) / 36)
    phase = (t - 22) * pi / 76
    lean = 10 * walk
    sway = -sin(phase) * walk
    twist = sin(phase - 1.22) * walk

    def roll(takeoff):
        phase = (t - takeoff) / 56
        return 11 * sin(2*pi*phase) * sin(pi*phase)**2 if 0 < phase < 1 else 0

    return {
        "hips.x": .055 * sway,
        "hips.y": sum(d * smooth((t - 107 - 76*i) / 72) for i, d in enumerate((.08, .11, .07)))
                  - (.042 + .011 * sin(phase * 2 + 1)) * walk,
        "hips.z": RUN * sum(d * s for d, s in zip((.5, 1, 1, .5), transfer)),
        "spine.rx": lean, "spine.rz": -2 * sway, "chest.ry": -7 * twist,
        "armL.rx": 24 * twist, "armR.rx": -24 * twist,
        "arm*.rz": 6 * walk, "fore*.rx": -16 * walk,
        "ankleL.rx": roll(32) + roll(184), "ankleR.rx": roll(108) + roll(260),
        "head.rx": -lean * .45, "head.ry": 7 * twist + 20 * smooth((t - 302) / 55),
    }


def build(name):
    fig = make_suit(name)

    def panel(x, y, z, w, h, depth, color):
        fig.shape.slab([(-w, -h), (w, -h), (w, h), (-w, h)], depth, (x, y, z),
                       (0, 0, 0, 1), linear(color), "root", MATTE, bevel=.022)

    for i, top in enumerate(TOPS):
        mid = FRONT + RUN * (i - .5)
        panel(0, top * .5 - .068, mid, .414, top * .5 + .044, .174, "#20304b")
        panel(0, top - .012, mid, .446, .012, .175, "#596e80")
        panel(0, top - .048, mid - .1745, .355, .007, .002, "#95d6ec")
        for side in (-1, 1):
            panel(.439 * side, top - .037, mid, .006, .013, .155, "#eb9837")
            for j in range(i+1):
                panel(.415 * side, top - .064, mid - .115 + .044 * j,
                      .004, .009, .013, "#b2f0ff")
    clips = {"idle": fig.record("idle", 2, lambda u: {"head.ry": 6*sin(2*pi*u)})}
    if name == "Copper":
        clips["attack"] = fig.record("attack", TICKS/120, body, loop=False)
    return pack_glb(name, fig.joints, fig.shape, clips, fig.glow, 1.4, 2.3)


def write(directory):
    directory.mkdir()
    (directory / "route.json").write_text(json.dumps(route(), indent=2) + "\n")
    pairs = [dict(source=i, target=i) for i in range(1, 20)]
    pairs[1]["translation_scale"] = 1  # Keep pelvis travel in scene metres.
    transfer = dict(schema=1, clip=1, state="attack", name="Traverse", pairs=pairs)
    (directory / "transfer.json").write_text(json.dumps(transfer, indent=2) + "\n")
    (directory / "Copper.glb").write_bytes(build("Copper"))
    (directory / "Tern-idle.glb").write_bytes(build("Tern"))


if __name__ == "__main__":
    write(Path(sys.argv[1]))
