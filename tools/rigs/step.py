"""Original articulated survey suits on a single practice stair, in metres.

Create fixtures with python3 -IB tools/rigs/step.py NEW_DIRECTORY. Both rigs
share a contact plan. The clip's authored FK anticipates a step and reach.
Only bin/character pin solves the three constraints.
"""
import json
from math import pi, sin
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from character import check_character
from character_mesh import GLOSS, MATTE, METAL, add, linear, mix, pack_glb, smooth
from character_rig import Figure

SUITS = {
    # hip height, shoulder height, arm length, shoulder width, shell
    "Copper": (.944, 1.504, .598, .414, "#db602a"),
    "Tern": (.817, 1.355, .512, .369, "#259e9f"),
}

PLAN = {"schema": 1, "clip": 1, "contacts": [
    {"chain": [6, 8, 10], "target": [.108, .273, .354], "pole": [.19, .8, 1.5],
     "start": 64, "end": 176, "blend": 36},
    {"chain": [7, 9, 11], "target": [-.108, .088, 0], "pole": [-.15, .8, 1.5],
     "start": 0, "end": 240},
    {"chain": [12, 14, 16], "target": [.299, 1.212, .418], "pole": [.76, .62, -.32],
     "start": 54, "end": 186, "blend": 42},
]}


def lift(t):
    up = smooth((t - .06) / .24) * smooth((.94 - t) / .24)
    swing = sin(2 * pi * t) * up
    # Lift the boot clear before planting it. IK pins the joint origin
    # during contact. It cannot decide how the toe should approach the tread.
    lift = smooth((t - .01) / .12) * smooth((.99 - t) / .12)
    carry = smooth((t - .27) / .13) * smooth((.73 - t) / .13)
    shin = 110 * lift - 52 * carry
    hip = -.5 * shin + 6 * lift - 21 * up
    lean = up * 11 + swing * 4
    return {
        "hips.y": -.079 * up - .025 * swing, "hips.x": -.026 * swing, "hips.z": .056 * up,
        "thighL.rx": hip, "shinL.rx": shin, "ankleL.rx": -hip - shin,
        "spine.rx": lean, "head.rx": -lean + 14 * swing, "head.ry": 12 * up,
        "armL.rx": -42 * up, "foreL.rx": -26 * up, "wristL.rx": 68 * up - lean,
        "armR.rx": 17 * up, "foreR.rx": -27 * up, "armR.rz": -11 * up,
        "gripL.rz": -40 * up,
    }


def make_suit(name, *, with_stair=False):
    hip, shoulder, arm, width, shell = SUITS[name]
    suit = Figure(check_character("humanoid"))
    shape = suit.shape
    neck = shoulder + .084
    suit.joint("hips", "root", (0, hip, 0))
    suit.joint("spine", "hips", (0, hip + .102, 0))
    suit.joint("chest", "spine", (0, shoulder - .204, 0))
    suit.joint("head", "chest", (0, neck, 0))
    suit.pair("thigh", "hips", (.108, hip, 0))
    suit.pair("shin", "thigh*", (.108, (hip + .088) * .5, .057))
    suit.pair("ankle", "shin*", (.108, .088, 0))
    suit.pair("arm", "chest", (.5 * width, shoulder, 0))
    suit.pair("fore", "arm*", (.5 * width + .041, shoulder - arm * .526, -.019))
    suit.pair("wrist", "fore*", (.5 * width + .057, shoulder - arm, .043))
    suit.pair("grip", "wrist*", (.5 * width + .057, shoulder - arm - .077, .043))

    ink, cloth, shell, ivory, steel, light = map(linear, (
        "#162032", "#364456", shell, "#f2eddc", "#86949d", "#ffc248"))
    ball = shape.ball

    def band(joint, a, b, r, color, material=MATTE):
        shape.tube([a, b], r, color, joint, material, segments=16)

    def box(joint, center, w, h, depth, color, material=MATTE):
        shape.slab([(-w, -h), (w, -h), (w, h), (-w, h)], depth, center, (0, 0, 0, 1),
                   color, joint, material, bevel=.085)

    def torso(p):
        w = smooth((p[1] - hip - .06) / .30)
        return {"spine": 1 - w, "chest": w}

    # Flexible pressure suit, webbing and a reflective helmet visor.
    ball((0, hip, 0), (.183, .132, .121), cloth, "hips")
    shape.tube([(0, y, 0) for y in (hip, hip + .15, shoulder - .086, shoulder, neck)],
               [.15, .131, .188, .19, .085], shell, torso, segments=20, flat=.735, up=(0, 0, 1))
    shape.tube([(0, hip + y, 0) for y in (.04, .114)], .167, ink, "hips", flat=.71, up=(0, 0, 1))
    box("hips", (0, hip + .074, .118), .049, .032, .014, steel, METAL)
    box("chest", (0, shoulder - .117, -.167), .139, .205, .062, ink)
    box("chest", (0, shoulder - .117, -.218), .118, .181, .022, ivory)
    box("chest", (0, shoulder - .098, .135), .073, .064, .018, ink)
    for i in range(3):
        box("chest", (0, shoulder - .062 - .027 * i, .155), .047, .006, .003, light if not i else steel)
    band("chest", (0, neck - .046, 0), (0, neck + .033, 0), .117, ink)
    ball((0, neck + .100, 0), (.129, .144, .142), ivory, "head", GLOSS)
    ball((0, neck + .103, .055), (.126, .096, .121), ink, "head", GLOSS)
    ball((0, neck + .112, .071), (.117, .078, .112), linear("#274569"), "head", METAL)
    for side, sign in (("L", 1), ("R", -1)):
        shape.tube([(sign * .134, shoulder + .035, -.107), (sign * .122, shoulder + .05, 0),
                    (sign * .101, shoulder - .028, .118), (sign * .084, hip + .113, .106)],
                   .025, ink, torso, flat=.39, up=(0, 0, 1))
        ball((sign * .128, neck + .113, -.023), (.022, .059, .052), shell, "head", GLOSS)
        upper, lower, foot, arm1, arm2, hand, fingers = [
            key + side for key in ("thigh", "shin", "ankle", "arm", "fore", "wrist", "grip")]
        a, b, c, d, e, f, g = map(suit.at, (upper, lower, foot, arm1, arm2, hand, fingers))
        band(upper, a, b, [.095, .064], cloth)
        band(upper, mix(a, b, .24), mix(a, b, .59), [.098, .085], shell)
        band(upper, mix(a, b, .48), mix(a, b, .55), [.093, .089], ivory)
        ball(b, .076, ink, lower)
        ball(add(b, (0, 0, .055)), (.069, .091, .042), ivory, lower, GLOSS)
        shape.tube([b, mix(b, c, .34), c], [.064, .078, .052], cloth, lower, segments=16)
        band(lower, mix(b, c, .60), mix(b, c, .81), [.079, .071], ink)
        band(lower, mix(b, c, .62), mix(b, c, .67), [.08, .08], light)
        ball(c, (.073, .087, .087), ink, foot)
        ball(add(c, (0, -.022, .066)), (.078, .06, .136), ink, foot)
        shape.tube([add(c, (0, y, .061)) for y in (-.088, -.057)], .142, steel, foot,
                   segments=20, flat=.56, up=(1, 0, 0))
        band(arm1, d, e, [.074, .053], shell)
        ball(d, (.086, .086, .083), ivory, arm1, GLOSS)
        band(arm1, mix(d, e, .41), mix(d, e, .52), [.071, .067], ink)
        ball(e, .063, ink, arm2)
        band(arm2, e, f, [.061, .043], shell)
        band(arm2, mix(e, f, .61), mix(e, f, .83), [.061, .055], ivory)
        band(arm2, mix(e, f, .85), f, [.052, .049], ink)
        ball(mix(f, g, .62), (.034, .061, .054), ink, hand)
        ball(add(f, (-sign * .024, -.045, .041)), (.016, .044, .022), steel, hand)
        for j in range(4):
            p = add(g, (0, 0, (j - 1.5) * .022))
            band(fingers, p, add(p, (-.022 * sign, -.06, 0)), [.014, .01], cloth)

    suit.glow = light
    if not with_stair:
        return suit

    # A fixed tread and rail make residuals visible. The ankle sits 88 mm
    # above the sole. These fixtures have no separate gameplay collision.
    box("root", (.206, .0875, .452), .248, .0875, .205, cloth)
    box("root", (.206, .176, .452), .255, .009, .21, steel)
    box("root", (.206, .13, .659), .224, .012, .004, light)
    band("root", (.25, .18, .418), (.25, 1.3, .418), .024, steel, METAL)
    band("root", (.25, 1.025, .418), (.25, 1.238, .418), .028, light)
    ball((.25, 1.3, .418), .031, ink, "root")
    return suit


def build(name, *, motion=True):
    suit = make_suit(name, with_stair=True)
    clips = {"idle": suit.record("idle", 2, lambda t: {"head.ry": sin(t * pi * 2) * 15})}
    if motion:
        clips["attack"] = suit.record("attack", 2, lift, loop=False)
    return pack_glb(name, suit.joints, suit.shape, clips, suit.glow, 1.3, 2.1)


def write(directory):
    directory.mkdir()
    (directory / "step.json").write_text(json.dumps(PLAN, indent=2) + "\n")
    for name in SUITS:
        (directory / (name + ".glb")).write_bytes(build(name))


if __name__ == "__main__":
    write(Path(sys.argv[1]))
