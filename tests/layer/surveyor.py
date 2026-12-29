"""An original survey android waves without letting go of the handrail."""
from math import pi, sin

from character_mesh import GLOSS, GLOW, MATTE, add, linear, pack_glb, smooth
from rigs import handoff, step


def wave(t):
    lift = smooth(t/.3)*smooth((1-t)/.3)
    glance = smooth(t/.18)*smooth((1-t)/.24)
    sweep = sin((t-.25)*pi*6)*lift
    # The overlay also moves the hips, legs and supporting arm. Those
    # channels must never leak into the walk when the mask is applied.
    return {
        "hips.y": .037*lift, "hips.x": -.05*lift, "thighL.rx": -15*glance,
        "armL.rx": -46*lift, "foreL.rx": -31*lift,
        "head.ry": 8-30*glance, "head.rx": -9*lift, "head.rz": 5*sweep,
        "armR.rx": -45*lift, "armR.rz": -78*lift, "armR.ry": 26*lift,
        "foreR.rx": -66*lift, "foreR.rz": -53*lift+12*sweep,
        "wristR.ry": 49*lift, "wristR.rz": -14*lift+24*sweep, "gripR.rz": 14+8*sweep,
        "eyeL.ry": -26*glance+9*sweep, "eyeR.ry": -26*glance+9*sweep,
        "jaw.rx": 24*lift*(.55+.45*sin(8*pi*t)),
    }


def build(name):
    suit = step.make_suit(name, with_stair=True)
    handoff.sleeves(suit)
    shell, ink, accent = map(linear, ("#efebdc", "#14233a", "#49deff"))
    head = suit.at("head")
    for sign, side in ((1, "L"), (-1, "R")):
        at = add(head, (sign*.041, .113, .164))
        suit.joint("eye"+side, "head", at)
        suit.shape.ball(at, (.026, .029, .023), shell, "head", GLOSS)
        suit.shape.ball(add(at, (0, 0, .019)), (.012, .014, .01), ink, "eye"+side)
        suit.shape.ball(add(at, (0, 0, .027)), .005, accent, "eye"+side, GLOW)
    suit.joint("jaw", "head", add(head, (0, .073, .119)))
    smile = [add(head, (x, y, z)) for x, y, z in ((-.032, .073, .171), (0, .062, .175), (.032, .073, .171))]
    suit.shape.tube(smile, .005, shell, "jaw", GLOW)
    # A bright second phalanx and palm marker read against the dark sleeve.
    grip = suit.at("gripR")
    for j, length in enumerate((.074, .089, .094, .086)):
        base = add(grip, (.018, -.046, .022*(j-1.5)))
        tip = add(grip, (.018, -length, .032*(j-1.5)))
        suit.shape.tube([base, tip], [.012, .009], shell, "gripR", MATTE)
        suit.shape.ball(tip, .009, shell, "gripR", MATTE)
    suit.shape.ball(add(grip, (.031, .022, .002)), (.008, .019, .019), accent, "wristR", GLOW)
    suit.shape.ball(add(grip, (.027, .012, .068)), (.015, .019, .023), shell, "wristR")
    # An unmasked child inherits the head turn, with no own rotation keys.
    antenna = add(head, (0, .191, -.067))
    suit.joint("aerial", "head", antenna)
    cap = add(antenna, (.055, .130, -.022))
    suit.shape.tube([antenna, cap], .009, shell, "aerial", MATTE)
    suit.shape.ball(cap, .015, accent, "aerial", GLOW)

    clips = {
        "idle": suit.record("idle", 2, lambda t: {"head.ry": 9*sin(2*pi*t)}),
        "attack": suit.record("attack", 2, step.lift, loop=False),
        "cheer": suit.record("cheer", 1, wave, loop=False),
    }
    source = pack_glb(name, suit.joints, suit.shape, clips, accent, 1.3, 2.1)
    mask = ["head", "armR", "foreR", "wristR", "gripR", "eyeL", "eyeR", "jaw"]
    keep = ["ankleL", "ankleR", "wristL"]
    plan = dict(schema=1, base=1, clip=2, state="attack", name="Rail signal",
                nodes=[suit.index[n]+1 for n in mask], protect=[suit.index[n]+1 for n in keep],
                mode="add", start=24, end=216, blend=24, weight=1)
    return source, plan
