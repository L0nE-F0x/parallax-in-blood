"""Two original stylized climbers. Use with tools/test_rig.py, or run
python3 -IB tools/rigs/stairs.py NEW_DIRECTORY for editable GLBs and plans.
"""
import json
from math import sin, pi
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from character import check_character
from character_kinds import humanoid
from character_mesh import linear, mul, pack_glb, smooth

PEOPLE = {"Lark": (1.6, "short", "#19706e"), "Sorrel": (1.36, "bob", "#c55026")}
SCALE = 2.0
# First and last planted ticks, riser height, footfall distance.
TREADS = {"L": (56, 184, .060, .195), "R": (108, 132, .096, .243)}
LIFT = 44
FRONT = .120


def gait(u):
    # Ascend, then reverse the same route. Author the swing and weight
    # transfer. The nominal clip was made for a pair of lower treads.
    tick = min(u, 1-u)*240
    mount = smooth((tick-58)/52)
    lean = smooth((tick-8)/44)
    sway = smooth(tick/20)-2*smooth((tick-44)/28)+mount
    pose = {"hips.x": -.025*sway, "hips.y": -.023*lean+.061*mount,
            "hips.z": .08*lean+.13*mount, "spine.rx": 12*lean-10*mount,
            "armL.rx": 20*sway, "armR.rx": -20*sway,
            "fore*.rx": -15*lean, "head.rx": 6*lean, "head.ry": -12*sway}
    for side, (begin, _, rise, travel) in TREADS.items():
        phase = max(0, min(1, 1+(tick-begin)/LIFT))
        pose["leg3"+side+".z"] = travel*smooth((phase-.25)/.65)
        pose["leg3"+side+".y"] = (rise-.015)*smooth(phase/.28)+.014*sin(pi*phase)**2+.035*sin(pi*phase)
    return pose


def build(name):
    legs, hair, color = PEOPLE[name]
    fig, _ = humanoid(check_character("humanoid", name, mood="calm", colors={"outfit": color},
                                     features={"outfit": "overalls", "hair": hair},
                                     proportions={"legs": legs, "head": .72, "body": 1.32, "arms": 1.32}))
    for region in dict.fromkeys(fig.regions(p[0]) for p in fig.clay.parts):
        fig.shape.clay(fig.clay.only(lambda joint: fig.regions(joint) == region))
    for clay, cell in fig.layers:
        fig.shape.clay(clay, cell=cell, lid=fig.lid)
    contacts = []
    for side, (start, end, rise, travel) in TREADS.items():
        foot = "leg3" + side
        x, y, z = fig.at(foot)
        x += fig.base[foot+".x"]
        # Treads belong to the stationary root in this motion fixture.
        for low, high, paint in ((0, rise-.008, "#394864"), (rise-.008, rise, "#db922e")):
            fig.shape.slab([(-.067, low), (.067, low), (.067, high), (-.067, high)],
                           .127, (x, 0, FRONT+.127), (0, 0, 0, 1), linear(paint), "root", bevel=.025)
        chain = [1+fig.index[part+side] for part in ("leg", "leg2", "leg3")]
        for first, last, height, at in ((0, start-LIFT, 0, 0), (start, end, rise, travel), (end+LIFT, 240, 0, 0)):
            contacts.append(dict(chain=chain, target=mul((x, y+height, z+at), SCALE),
                                 start=first, end=last, blend=22, pole=mul((1.25*x, .2, 1), SCALE)))
    clips = {"idle": fig.record("idle", 2, lambda t: {"head.ry": 10*sin(2*pi*t)}),
             "attack": fig.record("attack", 2, gait, loop=False)}
    # Keep bind points, mesh positions and translation channels in metres.
    fig.shape.points = [mul(p, SCALE) for p in fig.shape.points]
    joints = [(label, parent, mul(p, SCALE)) for label, parent, p in fig.joints]
    for _, tracks in clips.values():
        for key, curve in tracks.items():
            if key[1] == "translation":
                tracks[key] = [mul(p, SCALE) for p in curve]
    return pack_glb(name, joints, fig.shape, clips, fig.glow, 1.2, 1.9), dict(schema=1, clip=1, contacts=contacts)


def write(directory):
    directory.mkdir()
    for name in PEOPLE:
        model, plan = build(name)
        (directory / (name + ".glb")).write_bytes(model)
        (directory / (name + "-plan.json")).write_text(json.dumps(plan, indent=2)+"\n")


if __name__ == "__main__":
    write(Path(sys.argv[1]))
