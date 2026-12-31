#!/usr/bin/env python3
"""Make a rigged, animated character from a short description.

    python3 tools/character.py SPEC.json OUT.glb
    python3 tools/character.py --schema

One call returns a self-contained GLB 2.0 with a skeleton, soft weights and
nine clips: idle, move, dash, hurt, cheer, attack, jump, die and run. Only the
Python standard library is used. The same description gives the same bytes.

    glb, report = make_character(kind="quadruped", colors={"main": "#e8743b"})
    glb = bind_clips(glb, {"attack": "Bite"}, stride=1.2)
"""
import json
import sys
from pathlib import Path

if __package__:
    from .character_kinds import build
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from character_kinds import build

STATES = ("idle", "move", "dash", "hurt", "cheer", "attack", "jump", "die", "run")
MAX_GLB = 134217728


class CharacterError(ValueError):
    """The description or file cannot be used. The text says what to change."""


EARS = ("none", "round", "cat", "fox", "bunny", "floppy", "elf", "horns")
FEATURES = {
    "humanoid": {
        "ears": EARS,
        "hair": ("none", "short", "spiky", "bob", "ponytail", "mohawk"),
        "outfit": ("tunic", "robe", "armor", "overalls"),
        "tail": ("none", "fluffy", "thin", "stub"),
    },
    "quadruped": {
        "ears": EARS,
        "tail": ("none", "fluffy", "thin", "stub"),
        "muzzle": ("short", "long"),
        "pattern": ("plain", "belly", "socks", "stripes", "spots"),
    },
    "bird": {
        "beak": ("short", "long", "hook", "duck"),
        "crest": ("none", "tuft", "plume"),
        "pattern": ("plain", "belly", "mask"),
    },
    "blob": {
        "shape": ("drop", "round", "tall"),
        "top": ("none", "sprout", "horns", "antenna", "mushroom"),
        "feet": ("none", "stubs"),
    },
}
DEFAULT_FEATURES = {
    "humanoid": {"ears": "none", "hair": "short", "outfit": "tunic", "tail": "none"},
    "quadruped": {"ears": "fox", "tail": "fluffy", "muzzle": "short", "pattern": "belly"},
    "bird": {"beak": "short", "crest": "tuft", "pattern": "belly"},
    "blob": {"shape": "drop", "top": "sprout", "feet": "none"},
}
DEFAULT_COLORS = {
    "humanoid": {"main": "#f2b48c", "second": "#fff1dc", "accent": "#ffc53d", "outfit": "#2f8f83",
                 "dark": "#4a3030", "hair": "#6b3a26", "eyes": "#241a2e"},
    "quadruped": {"main": "#e8743b", "second": "#fff1dc", "accent": "#25b8a8", "outfit": "#25b8a8",
                  "dark": "#43282c", "hair": "#e8743b", "eyes": "#1d1726"},
    "bird": {"main": "#3f8ee0", "second": "#fdf3dd", "accent": "#ffb52e", "outfit": "#e85d4a",
             "dark": "#27406b", "hair": "#ffd34d", "eyes": "#1b1826"},
    "blob": {"main": "#58c96b", "second": "#c9f5b8", "accent": "#ffcf4a", "outfit": "#e85d4a",
             "dark": "#2c7a4b", "hair": "#3f9e4f", "eyes": "#1b2430"},
}
# Two things cannot sit in the same place.
ACCESSORIES = {
    "cap": "head", "wizard_hat": "head", "crown": "head", "helmet": "head", "flower": "head",
    "glasses": "face", "goggles": "face",
    "scarf": "neck", "bow": "neck", "bell": "neck",
    "cape": "back", "backpack": "back", "wings": "back",
    "sword": "right hand", "staff": "right hand", "lantern": "right hand",
    "shield": "left hand",
}
HANDS = ("right hand", "left hand")
PROPORTIONS = ("head", "body", "legs", "arms", "tail", "ears", "width")
MOODS = ("cheerful", "calm", "fierce", "sleepy", "shy")

_color = {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["kind"],
    "properties": {
        "kind": {"enum": list(FEATURES), "description": "Body plan. blob is a legless slime."},
        "name": {"type": "string", "minLength": 1, "maxLength": 40, "description": "Stored in the file."},
        "mood": {"enum": list(MOODS), "description": "Face, posture and how lively every clip is. Default cheerful."},
        "colors": {
            "type": "object", "additionalProperties": False,
            "properties": {name: _color for name in DEFAULT_COLORS["humanoid"]},
            "description": "main skin, fur, feathers or slime. second belly, muzzle and markings. outfit clothes, "
                           "hats and capes. accent trims and small things. dark boots, paws and nose. hair and eyes.",
        },
        "features": {
            "type": "object", "additionalProperties": False,
            "properties": {key: {"enum": sorted({v for kind in FEATURES.values() for v in kind.get(key, ())})}
                           for key in dict.fromkeys(k for kind in FEATURES.values() for k in kind)},
            "description": "Per kind. Ears are animal ears: people have none. " + " ".join(
                f"{kind}: " + ", ".join(f"{k} {'|'.join(v)}" for k, v in rows.items()) + "." for kind, rows in FEATURES.items()),
        },
        "accessories": {
            "type": "array", "maxItems": 5, "uniqueItems": True, "items": {"enum": list(ACCESSORIES)},
            "description": "One per place. " + " ".join(
                f"{place}: {', '.join(a for a, p in ACCESSORIES.items() if p == place)}."
                for place in dict.fromkeys(ACCESSORIES.values())) + " Hands need a humanoid. "
                "A wizard_hat or helmet hides cat, fox and round ears.",
        },
        "proportions": {
            "type": "object", "additionalProperties": False,
            "properties": {name: {"type": "number", "minimum": 0.6, "maximum": 1.6} for name in PROPORTIONS},
            "description": "Multipliers, 1 is the default build.",
        },
    },
}


def _table(value, name, keys):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise CharacterError(f"{name} must be an object.")
    for key in value:
        if key not in keys:
            raise CharacterError(f"{name} has no '{key}'. Choose from {', '.join(keys)}.")
    return value


def check_character(kind, name="Character", mood="cheerful", colors=None, features=None, accessories=None, proportions=None):
    """Return the complete description with defaults filled in, or raise CharacterError."""
    if not isinstance(kind, str) or kind not in FEATURES:
        raise CharacterError(f"kind must be one of {', '.join(FEATURES)}.")
    if not isinstance(name, str) or not name.strip() or len(name) > 40 or not name.isprintable():
        raise CharacterError("name must be 1 to 40 printable characters.")
    if mood not in MOODS:
        raise CharacterError(f"mood must be one of {', '.join(MOODS)}.")
    palette = dict(DEFAULT_COLORS[kind])
    for key, value in _table(colors, "colors", tuple(palette)).items():
        if not isinstance(value, str) or len(value) != 7 or value[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in value[1:]):
            raise CharacterError(f"colors.{key} must look like #e8743b.")
        palette[key] = value.lower()
    chosen = dict(DEFAULT_FEATURES[kind])
    for key, value in _table(features, f"features of a {kind}", tuple(chosen)).items():
        if value not in FEATURES[kind][key]:
            raise CharacterError(f"features.{key} of a {kind} must be one of {', '.join(FEATURES[kind][key])}.")
        chosen[key] = value
    if accessories is None:
        accessories = []
    if not isinstance(accessories, (list, tuple)) or len(accessories) > 5:
        raise CharacterError("accessories must be a list of at most 5 names.")
    places = {}
    for item in accessories:
        if not isinstance(item, str) or item not in ACCESSORIES:
            raise CharacterError(f"There is no accessory '{item}'. Choose from {', '.join(ACCESSORIES)}.")
        place = ACCESSORIES[item]
        if place in places:
            raise CharacterError(f"'{places[place]}' and '{item}' both go on the {place}. Keep one.")
        if place in HANDS and kind != "humanoid":
            raise CharacterError(f"A {kind} has no hands for '{item}'. Use a humanoid or another accessory.")
        places[place] = item
    sizes = dict.fromkeys(PROPORTIONS, 1.0)
    for key, value in _table(proportions, "proportions", PROPORTIONS).items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.6 <= value <= 1.6:
            raise CharacterError(f"proportions.{key} must be a number from 0.6 to 1.6.")
        sizes[key] = float(value)
    return {"kind": kind, "name": name.strip(), "mood": mood, "colors": palette, "features": chosen,
            "accessories": sorted(accessories), "proportions": sizes}


def make_character(kind, name="Character", mood="cheerful", colors=None, features=None, accessories=None, proportions=None):
    """Return (glb bytes, report). Raises CharacterError when a value is not allowed.

    The report holds the completed spec, vertices, triangles, joints, bytes,
    height and stride in model units, and seconds for each clip.
    """
    spec = check_character(kind, name, mood, colors, features, accessories, proportions)
    glb, report = build(spec)
    return glb, {"spec": spec, "bytes": len(glb), **report}


def _chunks(data):
    if not isinstance(data, (bytes, bytearray)) or not 28 <= len(data) <= MAX_GLB or data[:8] != b"glTF\x02\0\0\0":
        raise CharacterError("Expected a binary glTF 2.0 file (.glb) of at most 128 MiB.")
    size = int.from_bytes(data[12:16], "little")
    if int.from_bytes(data[8:12], "little") != len(data) or data[16:20] != b"JSON" or 20 + size > len(data):
        raise CharacterError("The GLB header is damaged.")
    try:
        doc = json.loads(bytes(data[20:20 + size]))
    except (ValueError, RecursionError):
        raise CharacterError("The GLB has damaged JSON.") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("asset"), dict):
        raise CharacterError("The GLB has no asset record.")
    return doc, bytes(data[20 + size:])


def clip_names(glb):
    """Names of the clips in a GLB, as bind_clips and the importers know them."""
    clips = _chunks(glb)[0].get("animations", [])
    if not isinstance(clips, list) or not all(isinstance(c, dict) for c in clips):
        raise CharacterError("The GLB has a damaged animation list.")
    return [c["name"] if isinstance(c.get("name"), str) and c["name"] else f"Clip {i + 1}" for i, c in enumerate(clips)]


def bind_clips(glb, clips=None, stride=None, yaw=None):
    """Store which clip each state plays and return the new GLB bytes.

    clips maps a state (idle, move, dash, hurt, cheer, attack, jump, die, run)
    to a clip name, to None for the importer's own motion, or to "" to go back
    to matching by name. stride is the distance in file metres that one loop of
    the move clip covers. yaw turns a model that does not face +Z, in degrees.
    Values that are not given stay as they are.
    """
    doc, tail = _chunks(glb)
    names = clip_names(glb)
    extras = doc["asset"].get("extras")
    extras = extras if isinstance(extras, dict) else {}
    own = extras.get("parallax")
    own = dict(own) if isinstance(own, dict) else {}
    stored = own.get("clips")
    stored = dict(stored) if isinstance(stored, dict) else {}
    for state, clip in _table(clips, "clips", STATES).items():
        if clip == "":
            stored.pop(state, None)
        elif clip is None or clip in names:
            stored[state] = clip
        else:
            raise CharacterError(f"There is no clip '{clip}' for {state}. The file has {', '.join(names) or 'no clips'}.")
    for key, value, limit in (("stride", stride, 10000), ("yaw", yaw, 360)):
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not (0 if key == "stride" else -limit) <= value <= limit:
            raise CharacterError(f"{key} must be a number {'from 0 to 10000' if key == 'stride' else 'from -360 to 360'}.")
        own[key] = value
    if stored:
        own["clips"] = stored
    else:
        own.pop("clips", None)
    extras["parallax"] = own
    doc["asset"]["extras"] = extras
    return encode(doc, tail)


def encode(doc, tail):
    text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode()
    text += b" " * (-len(text) % 4)
    return b"".join((b"glTF\x02\0\0\0", (20 + len(text) + len(tail)).to_bytes(4, "little"),
                     len(text).to_bytes(4, "little"), b"JSON", text, tail))


def main(args):
    if args == ["--schema"]:
        print(json.dumps(SCHEMA, indent=2))
        return 0
    if len(args) != 2 or not args[1].endswith(".glb"):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        spec = json.loads(Path(args[0]).read_text())
        if not isinstance(spec, dict) or "kind" not in spec or set(spec) - set(SCHEMA["properties"]):
            raise CharacterError(f"The description must be an object with kind and any of {', '.join(SCHEMA['properties'])}.")
        glb, report = make_character(**spec)
        with open(args[1], "xb") as out:
            out.write(glb)
    except (OSError, ValueError) as error:
        print(f"Could not make the character. {error}", file=sys.stderr)
        return 1
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
