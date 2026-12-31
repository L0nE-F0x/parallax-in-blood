"""Gameplay sections of a PARALLAX 6 scene: typed records, file rows and operations.

PLAY.md is the contract. Every range, default, name and unit comes from the SDK's
own `bin/play schema`, so this file never disagrees with the runtime. JSON uses
names for enumerations, lists for bit sets and #RRGGBB for colours. Whether a game
can be won is decided by bin/play, never here.
"""
import json
import math
import os
from pathlib import Path
import re
import subprocess

if __package__:
    from .spec import BOOL, array, check, choice, integer, obj, pattern
else:
    from spec import BOOL, array, check, choice, integer, obj, pattern

SDK = Path(__file__).resolve().parents[1]
EXT = ".exe" if os.name == "nt" else ""
KINDS = ("component", "component_remove", "game", "rule", "rule_remove", "rules_clear", "text", "lamp", "lamp_remove", "stream")
# These name something in a square instead of the scene.
WORLD_ACTIONS = {"remove_scenery", "restore_scenery"}
# One thing that acts in a square can be the subject of these.
ACTOR_EVENTS = {"collected", "defeated"}
SLOTS, RULES, TEXT_SET, SETTING_COLUMNS = 24, 64, 50, 48
# The words of the menus come after both sets, each beside its translation.
MENU_TEXT, MENU_WORDS = 2 * TEXT_SET, 70
TEXTS = MENU_TEXT + 2 * MENU_WORDS
TEXT_NAMES = ("title", "goal", "hint", "win", "lose", "instructions")
HUD_TEXTS = {32: "counter", 33: "goal_open", 34: "touch_hint", 35: "damage_tip", 36: "time_tip",
             **{37+i: f"item_{slot}" for i, slot in enumerate("abcd")}, 41: "shop", 42: "bag",
             43: "close", 44: "chosen", 45: "sold", 46: "free", 47: "need", 48: "unavailable", 49: "language"}


def text_slot(op):
    """The public shorthand and a stored index name the same field on rebase."""
    index = op["index"]
    if op.get("alternate"):
        check(index < TEXT_SET or index >= MENU_TEXT and index % 2 == 0,
              "For alternate text use the original index: 0 to 49, or an even one from 100.")
        index += TEXT_SET if index < TEXT_SET else 1
    return index


def text_name(index):
    if index >= MENU_TEXT:
        return ("alternate_" if index % 2 else "") + "menu_" + tables().menu_words[(index - MENU_TEXT) // 2]
    slot = index % TEXT_SET
    name = TEXT_NAMES[slot] if slot < len(TEXT_NAMES) else HUD_TEXTS.get(slot, "message")
    return ("alternate_" if index >= TEXT_SET else "") + name


# Rows that name a placement. In other rows the same column is a plain number.
ITEM_EVENTS = {f"{op}_{slot}" for op in ("has", "spend") for slot in "abcd"}
# Something to buy or choose. Each offers its action on the screen of a shop or the bag.
PAID_EVENTS = {f"{op}_{slot}" for op in ("buy", "buy_once") for slot in "abcd"}
OFFER_EVENTS = PAID_EVENTS | {"choose", "choose_once"}
ITEM_ACTIONS = {f"add_{slot}" for slot in "abcd"}
LIGHT_NAMES = ("start", "dawn", "day", "dusk", "night", "storm", "danger")
STORY_ACTIONS = {f"light_{name}" for name in LIGHT_NAMES} | {"flash"}


def switched(before, action, fields):
    """Rebase must account for implicit edits to a rule's old target and amount."""
    if before == action or {before, action} <= WORLD_ACTIONS:
        return fields
    if before in WORLD_ACTIONS or {before, action} & (STORY_ACTIONS | ITEM_ACTIONS | {"particle_burst"}):
        return {"value": int(action in ITEM_ACTIONS), "object": 0, **fields}
    return fields


def check_story(row, *, inspect=False):
    """Only pass bounded numeric evidence and known preset names to a client."""
    if "story_light" not in row:
        return
    look = row["story_light"]
    caps = {"from": len(LIGHT_NAMES)-1, "to": len(LIGHT_NAMES)-1, "share": 1000, "flash": 1000}
    keys = set(caps)
    if inspect:
        caps["calm_flash"] = 180
        keys.update(("calm_flash", "thunder"))
    check(isinstance(look, dict) and set(look) == keys and all(type(look[k]) is int and 0 <= look[k] <= cap for k, cap in caps.items())
          and (not inspect or type(look["thunder"]) is bool), "Invalid story lighting report. Rebuild the project player.")
    row["story_light"] = {**look, "previous": LIGHT_NAMES[look["from"]], "target": LIGHT_NAMES[look["to"]]}



SUBJECT_IDS = ITEM_EVENTS | OFFER_EVENTS | {"landing", "footstep", "collected", "opened", "pressed", "defeated", "entered", "health"}
OBJECT_IDS = {"open", "close", "show", "hide", "speed", "spawn", "teleport", "play", "loop", "stop", "particle_burst"}
REBUILD = "Build it with make bin/play, or install a current Parallax SDK."
PRESETS = 8                             # a higher value of particle_burst is an effect of the author, from effect_1 on

# Advice for tools/list. It explains a field and never states a limit.
NOTES = {
    "components": {
        "role": "What it does. Exactly one player", "motion": "How it moves",
        "link": "Door for a key or switch, template for a spawner or turret, target for a zone",
        "radius": "Contact radius. 0 uses the model", "speed": "0 uses the motion default",
        "range": "Patrol length, sight, orbit radius or turret reach",
        "angle": "Patrol or fire direction, orbit phase",
        "period": "Fire or spawn interval, hazard cycle, respawn delay",
        "value": "Points, damage, heal amount, spawn count. For power 1 heal, 2 shield, 3 haste, 4 magnet, 5 rapid fire",
        "health": "Hits to defeat. 0 is one hit for enemies and unbreakable for walls",
        "flags": "optional is not needed to win. template is hidden and copied by spawners and shots",
        "scale": "Size as a share of the placement height", "lift": "Above the ground",
        "tint": "Multiplies the model colour. none clears it"},
    "settings": {
        "control": "slide moves on X only. runner always advances toward -Z", "accel": "100 is instant",
        "dash_speed": "0 turns the dash off", "dash_ticks": "120 ticks are one second", "jump": "Jump height. 0 is off",
        "attack": "How the player defeats enemies", "shot": "Template placement the player shoots",
        "held": "Template placement whose model is held in view in first person, 0 for none",
        "health": "Hearts per life", "invulnerable": "After a hit", "time_limit": "0 is none",
        "time_wins": "Surviving the time limit wins", "win": "All chosen must hold. The goal opens last",
        "bound_x": "Half width of the play area. 0 is open", "bound_z": "Half depth of the play area. 0 is open",
        "combo": "Time to chain pickups for more points", "camera_yaw": "0 looks toward -Z",
        "camera": "third_person follows behind (walk, mouse/right stick). Try camera_height 22, camera_distance 52, camera_fov 60. "
                  "first_person sees/attacks from eyes (FOV 70). Both start facing player heading",
        "camera_lag": "0 is rigid", "accent": "Interface and effects",
        "wake_strength": "Natural follows hull size. Ripples simulates local waves. 0 is Off. Safe grid water only",
        "impact_spray": "Spray and arc on damage. 0 is Off. Safe grid water only",
        "dark": "Takes the light of sun and sky away. 100 is a night in which only lamps show the way",
        "soundtrack": "Music by its number in project_sound. 0 is the tune of music"},
    "lamps": {
        "reach": "Where it ends", "strength": "100 is a street lamp. 0 is dark",
        "height": "Of the object's height", "side": "The same to its right",
        "front": "The same to its front", "flicker": "40 is a fire",
        "cone": "Width of a beam. 0 shines all round", "tilt": "A beam points: 90 down, 0 ahead, -90 up",
        "turn": "Away from the front"},
    "rules": {
        "event": "When", "subject": "ID, 0 any (health 0 player). Phase number. has_/spend_ zone, 0 anywhere. buy_/choose zone, 0 bag. footstep/landing platform/zone, 0 other ground",
        "count": "Threshold or 0.1 s. has_/spend_/buy_ 1..9999 (default 1), has_/spend_ once in row order. footstep 0 both, 1 left, 2 right. landing min 0.1 m/s",
        "action": "Then", "object": "Placement ID. 0 = Player for particle_burst, everywhere for play/loop/stop",
        "value": "Amount (add_ +1), burst preset, light_ fade 0..9999 x 0.1s, flash 0. set_attack 0..4 none/dash/shoot/melee/stomp. "
                 "Sound ID. stop 0 all loops. music 0 soundtrack, -1 silence", "text": "Text index for say, or an offer's 'Name: what it does'"},
}


class Column:
    """One integer column of the file and its JSON form."""

    def __init__(self, row, section):
        self.name, self.kind, self.names = row["name"], row.get("kind"), row.get("names") or []
        self.low, self.high, self.unit = row.get("low"), row.get("high"), row.get("unit", "")
        check(type(self.low) is int and type(self.high) is int and self.low <= self.high, f"no range for {self.name}")
        # role, event and action have no default, because the agent must choose them.
        self.required = "default" in row and row["default"] is None
        default = self.low if self.required else row.get("default")
        check(type(default) is int and self.low <= default <= self.high, f"no default for {self.name}")
        check(self.kind in ("int", "bool", "enum", "bits", "colour", "id", "sound"), f"unknown kind for {self.name}")
        size = {"enum": self.high - self.low + 1, "bits": self.high.bit_length()}.get(self.kind, 0)
        check(len(self.names) == size and all(isinstance(n, str) and n for n in self.names),
              f"names of {self.name} do not match its range")
        self.note = ". ".join(filter(None, (self.unit and f"In {self.unit}", row.get("note") or NOTES.get(section, {}).get(self.name))))
        self.water = section == "settings" and self.name in ("wake_strength", "impact_spray")
        self.ripples = self.water and self.name == "wake_strength" and self.low <= -2
        self.usual, self.initial = default, self.load(default)

    def load(self, n):
        if self.ripples and n == -2:
            return "Ripples"
        if self.water:
            return "Natural" if n == 0 else "Off" if n == -1 else n
        if self.kind == "enum":
            return self.names[n - self.low]
        if self.kind == "bits":
            return [name for i, name in enumerate(self.names) if n >> i & 1]
        if self.kind == "colour":
            return "none" if n < 0 else f"#{n:06x}"
        return bool(n) if self.kind == "bool" else n

    def save(self, v):
        if self.ripples and v == "Ripples":
            return -2
        if self.water:
            return 0 if v == "Natural" else -1 if v in ("Off", 0) else v
        if self.kind == "enum":
            return self.names.index(v) + self.low
        if self.kind == "bits":
            return sum(1 << i for i, name in enumerate(self.names) if name in v)
        if self.kind == "colour":
            return -1 if v == "none" else int(v[1:], 16)
        return int(v)

    def schema(self):
        extra = {**({} if self.required else {"default": self.initial}),
                 **({"description": self.note} if self.note else {})}
        if self.water:
            options = choice("Natural", "Off", "Ripples") if self.ripples else choice("Natural", "Off")
            return {"anyOf": [options, integer(0, self.high)], **extra}
        if self.kind == "enum":
            return {**choice(*self.names), **extra}
        if self.kind == "bits":
            return {"type": "array", "minItems": 0, "maxItems": len(self.names), "uniqueItems": True,
                    "items": choice(*self.names), **extra}
        if self.kind == "colour":
            return {**pattern("(?:#[0-9a-fA-F]{6}|none)" if self.low < 0 else "#[0-9a-fA-F]{6}"), **extra}
        if self.kind == "bool":
            return {**BOOL, **extra}
        # A negative ID stands for a placement added earlier in the same batch.
        return {**integer(-128 if self.kind == "id" else self.low, self.high), **extra}


class Tables:
    def __init__(self, doc):
        check(isinstance(doc, dict), "not an object")
        self.bursts = doc.get("burst_presets", [])
        check(isinstance(self.bursts, list) and len(self.bursts) <= 64 and
              all(isinstance(b, str) and b for b in self.bursts), "invalid burst presets")
        self.text_limits = doc.get("text_limits")
        check(isinstance(self.text_limits, list) and len(self.text_limits) >= len(TEXT_NAMES)
              and all(type(n) is int and 0 < n <= 200 for n in self.text_limits), "missing text limits")
        check(doc.get("text_set_size") == TEXT_SET and len(self.text_limits) == TEXTS and
              self.text_limits[:TEXT_SET] == self.text_limits[TEXT_SET:MENU_TEXT], "missing or mismatched language slots")
        self.menu_words = doc.get("menu_words")
        check(isinstance(self.menu_words, list) and len(self.menu_words) == MENU_WORDS and
              all(isinstance(w, str) and re.fullmatch("[a-z_]+", w) for w in self.menu_words), "missing menu words")

        def columns(section):
            rows = doc.get(section)
            check(isinstance(rows, list) and all(isinstance(r, dict) for r in rows), f"missing {section}")
            # Reserved settings have no name and stay 0. The ID is a component's key, not one of its fields.
            return [Column(r, section) for r in rows if r.get("name") not in ("", None, "id")]
        self.settings, self.components, self.rules, self.lamps = map(columns, ("settings", "components", "rules", "lamps"))
        for section, needed in (("settings", {"win", "shot", "held"}), ("components", {"role", "link"}),
                                ("rules", {"event", "action", "subject", "object"}), ("lamps", {"colour", "reach"})):
            check(needed <= {c.name for c in getattr(self, section)}, f"unexpected {section}")
        check(len(self.settings) <= SETTING_COLUMNS, "too many settings")

        self.systems = {}
        for row in doc.get("systems", []):
            check(isinstance(row, dict) and re.fullmatch("[a-z_]{1,24}", str(row.get("name"))) and row.get("key") in ("", "id", "index")
                  and row["name"] not in KINDS and type(row.get("most")) is int and row["most"] > 0, "invalid system")
            self.systems[row["name"]] = {**row, "columns": [Column(r, row["name"]) for r in row["fields"]]}

    def columns(self, section):
        return self.systems[section]["columns"] if section in self.systems else getattr(self, section)

    def defaults(self, section):
        return {c.name: list(c.initial) if c.kind == "bits" else c.initial for c in self.columns(section)}

    def canonical(self, section, record):
        """The one form the scene stores, so that equal values compare equal."""
        table = {c.name: c for c in self.columns(section)}
        return {k: table[k].load(table[k].save(v)) if k in table else v for k, v in record.items()}

    def burst_value(self, op, action):
        value = op.get("value")
        if isinstance(value, str):
            check(action == "particle_burst" and value in self.bursts,
                  "Named presets require the particle_burst action. Use an amount for other rules.")
            return {**op, "value": self.bursts.index(value)}
        if action == "particle_burst" and value is not None:
            check(type(value) is int and 0 <= value < len(self.bursts),
                  "Choose a particle_burst preset such as sparks, dust or water_splash.")
        return op

    def text_limit(self, index):
        return self.text_limits[index] if index < len(self.text_limits) else 80

    def operations(self):
        def fields(section):
            out = {c.name: c.schema() for c in self.columns(section)}
            if section == "rules" and self.bursts:
                value = out["value"]
                presets = self.bursts[:PRESETS + 1]
                out["value"] = {"anyOf": [value, choice(*presets), *([pattern("effect_([1-9]|1[0-6])")] if len(self.bursts) > len(presets) else [])],
                                "description": value.pop("description", "")}
            return out
        top = next(c.high for c in self.components if c.name == "link")
        handle = {**integer(-128, top),
                  "description": "ID. -1 first added, -2 second"}
        note = ("0..5 title/goal/hint/win/lose/instructions ("
                + "/".join(map(str, self.text_limits[:6])) + "). 6..31 say (80). 32 counter (40). "
                "33 goal_open (60). 34 touch_hint (80, defaults to hint). 35/36 damage_tip/time_tip (56). 37..40 item_a..d (10). "
                "41/42 shop or choice title/bag (24). 43..46 close/chosen/sold/free (16). 47 need (# is missing amount), "
                "48 unavailable (24). 49 language name (16). 50..99 are translations of 0..49. "
                "100+ menu words, blank is English; inspect lists them once 99 is set.")
        def system(name, row):
            key = {"id": {"id": handle}, "index": {"index": {**integer(0, row["most"] - 1), "description": "Row count appends"}}}.get(row["key"], {})
            if name == "ground":
                key = {"layer": fields(name)["layer"]}
            return obj({"op": {**choice(name), "description": row["note"]}, **fields(name), **key,
                        "remove": BOOL if key else {**BOOL, "description": "Take the system away"}}, "op", *key)
        return {
            # The operation stream writes the rows of beds.
            **{name: system(name, row) for name, row in self.systems.items() if name != "beds"},
            **({"stream": obj({
                "op": {**choice("stream"), "description": "A brook or pond with natural banks. Counts as 3 additions, 1 without flow"},
                "through": array({"type": "array", "minItems": 2, "maxItems": 4, "items": {"type": "number", "minimum": -1800, "maximum": 1800}}, 1, 24,
                                 description="Downstream [x,z] in m or [x,z,width,depth]. One point is a pond"),
                "width": {**integer(5, 1000), "description": "0.1 m, usually 60"}, "depth": {**integer(2, 60), "description": "0.1 m, usually 12"},
                "level": {**integer(-50, 0), "description": "Water, 0.1 m, usually -2"},
                "flow": {**integer(0, 200), "description": "0.1 m³/s. Runs gently by itself"},
                "rough": {**integer(0, 100), "description": "Percent, usually 40"},
                "tint": {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"},
                "number": {**integer(0, 7), "description": "Dig this one again"},
                "remove": {**BOOL, "description": "Fill it in"}}, "op")} if {"beds", "water"} <= self.systems.keys() else {}),
            "component": obj({"op": choice("component"), "id": handle, **fields("components")}, "op", "id"),
            "component_remove": obj({"op": choice("component_remove"), "id": handle}, "op", "id"),
            "lamp": obj({"op": {**choice("lamp"), "description": "16 active. High shows beams in fog over 20."},
                         "id": handle, **fields("lamps")}, "op", "id"),
            "lamp_remove": obj({"op": choice("lamp_remove"), "id": handle}, "op", "id"),
            "game": obj({"op": choice("game"), **fields("settings")}, "op"),
            "rule": obj({"op": choice("rule"), "index": {**integer(0, RULES - 1), "description": "Rule count appends. rule_id checks this row"},
                         "rule_id": integer(1, 2147483646), "to": {**integer(0, RULES - 1), "description": "Move to final index"},
                         "square": array(integer(-32, 31), 2, 2, description="remove_scenery, restore_scenery: [rx,rz] for world object ID"),
                         **fields("rules")}, "op", "index"),
            "rule_remove": obj({"op": choice("rule_remove"), "index": integer(0, RULES - 1), "rule_id": integer(1, 2147483646)}, "op", "index"),
            "rules_clear": obj({"op": {**choice("rules_clear"), "description": "Clear all rules. Restart at 0"}}, "op"),
            "text": obj({"op": choice("text"), "index": {**integer(0, TEXTS - 1), "description": note},
                         "alternate": {**BOOL, "description": "Translate index 0..49. Stored at index + 50. Empty falls back to the original."},
                         "value": {**pattern(r"(?:[!-}](?:[ -}]{0,198}[!-}])?)?"),
                                   "description": "Printable ASCII without ~, no space at either end. Empty clears it"}},
                        "op", "index", "value"),
        }


_state = {"tables": None, "reason": None}


def kinds():
    """The operations that belong to a game. Optional systems bring theirs along."""
    return (*KINDS, *(_state["tables"].systems if _state["tables"] else ()))


def system_names():
    return tuple(_state["tables"].systems) if _state["tables"] else ()


def connect(executable=None):
    """Read the runtime's own tables. Return the reason if that fails, so older tools can stay alive."""
    executable = executable or SDK / "bin" / ("play" + EXT)
    _state.update(tables=None, reason=None)
    if not os.path.isfile(executable):
        _state["reason"] = f"Gameplay needs bin/play, which is missing from this SDK. {REBUILD}"
        return _state["reason"]
    try:
        result = subprocess.run([executable, "schema"], timeout=20, stdin=subprocess.DEVNULL, capture_output=True)
        check(result.returncode == 0 and len(result.stdout) <= 1 << 18, "no schema command")
        doc = json.loads(result.stdout)
        tables = Tables(doc)
        tables.styles = doc.get("styles")
        if tables.styles is None:
            # A runtime from before the schema had them.
            usage = subprocess.run([executable, "--help"], timeout=20, stdin=subprocess.DEVNULL, capture_output=True)
            found = re.search(rb"--style ([a-z]+(?:\|[a-z]+)+)", usage.stdout + usage.stderr)
            tables.styles = found[1].decode().split("|") if found else []
        check(isinstance(tables.styles, list) and {"expert", "careful", "idle"} <= set(tables.styles)
              and all(re.fullmatch("[a-z]{1,16}", s) for s in tables.styles), "no playtest styles")
        _state["tables"] = tables
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        detail = str(error)[:80] if type(error) is ValueError else "no readable schema"
        _state["reason"] = f"bin/play does not match these tools ({detail}). {REBUILD}"
    return _state["reason"]


def tables():
    if _state["tables"] is None:
        # Look once more. An operator may have built it since this server started.
        reason = connect()
        check(reason is None, reason)
    return _state["tables"]


def whole(row, columns, what):
    parts = row.split(" ")
    check(len(parts) == columns and all(re.fullmatch(r"-?[0-9]{1,10}", v) for v in parts),
          f"Malformed {what} row in the scene.")
    return list(map(int, parts))


def fill(row, columns, first):
    """A row from before the later columns, with their usual values."""
    given = row.count(" ") + 1
    if first <= given < len(columns):
        row += "".join(f" {c.usual}" for c in columns[given:])
    return row


def load(values, columns, what):
    record = {}
    for n, c in zip(values, columns):
        check(c.low <= n <= c.high, f"{what} {c.name} is {n}. Use {c.low} to {c.high}.")
        record[c.name] = c.load(n)
    return record


class Game:
    """The gameplay half of a scene. Records hold every field in JSON form."""

    def __init__(self):
        self.settings = tables().defaults("settings")
        self.components, self.rules, self.texts, self.lamps = {}, [], {}, {}
        self.rule_ids, self.next_rule_id = [], 1
        self.systems = {}  # name: rows in the order of the file

    def __bool__(self):
        return bool(self.components or self.rules or self.next_rule_id > 1 or self.texts or self.lamps or self.systems or self.settings != tables().defaults("settings"))

    @classmethod
    def parse(cls, settings, components, rules, texts, ids, lamps=(), identity=(), sections=()):
        t, game = tables(), cls()
        values = whole(settings, SETTING_COLUMNS, "settings")
        check(not any(values[len(t.settings):]), "Reserved game settings must be 0.")
        game.settings = load(values, t.settings, "Game setting")
        last = 0
        for row in components:
            ident, *values = whole(row, len(t.components) + 1, "component")
            check(last < ident, "Components must be in ascending ID order without repeats.")
            check(ident in ids, f"Component {ident} has no placement.")
            game.components[ident] = load(values, t.components, f"Component {ident}")
            last = ident
        for i, row in enumerate(rules):
            game.rules.append(load(whole(row, len(t.rules), "rule"), t.rules, f"Rule {i}"))
        n = len(rules)
        game.rule_ids, game.next_rule_id = list(range(1, n + 1)), n + 1
        if identity:
            next_id, *assigned = identity
            check(n + 1 <= next_id <= 2147483647 and len(assigned) == len(set(assigned)) == n
                  and all(1 <= k < next_id for k in assigned),
                  "Expected the next rule ID and one distinct positive ID below it per rule.")
            check(next_id > n + 1 or assigned != game.rule_ids, "Omit redundant sequential rule IDs.")
            game.rule_ids, game.next_rule_id = assigned, next_id
        last = -1
        for row in texts:
            index, _, token = row.partition(" ")
            check(re.fullmatch("[0-9]{1,3}", index) and last < int(index) < TEXTS and re.fullmatch("[!-~]+", token),
                  f"Expected ascending text indexes 0 to {TEXTS - 1} with one token each.")
            last = int(index)
            check(len(token) <= t.text_limit(last), f"Text {last} exceeds {t.text_limit(last)} characters.")
            game.texts[last] = token.replace("~", " ")
        last = 0
        for row in lamps:
            ident, *values = whole(row, len(t.lamps) + 1, "light")
            check(last < ident, "Lights must be in ascending ID order without repeats.")
            check(ident in ids, f"Light {ident} has no placement.")
            game.lamps[ident] = load(values, t.lamps, f"Light {ident}")
            last = ident
        at, names = 0, list(t.systems)
        while at < len(sections):
            head = re.fullmatch("@([a-z_]+) ([1-9][0-9]{0,3})", sections[at])
            check(head and head[1] in t.systems, "The scene uses a system that this version does not know.")
            name, count = head[1], int(head[2])
            check(name in names and count <= t.systems[name]["most"] and at + count < len(sections), f"Malformed section @{name}.")
            names = names[names.index(name) + 1:]
            columns = t.columns(name)
            first = t.systems[name].get("first", len(columns))
            rows = [load(whole(fill(row, columns, first), len(columns), name), columns, f"@{name} {i}") for i, row in enumerate(sections[at + 1:at + 1 + count])]
            if t.systems[name]["key"] == "id":
                found = [r["id"] for r in rows]
                check(found == sorted(set(found)), f"@{name} needs placement IDs in ascending order without repeats.")
                for ident in found:
                    check(ident in ids, f"@{name} ID {ident} has no placement. Remove its row or restore the placement.")
            game.systems[name] = rows
            at += count + 1
        return game

    def count_suffix(self):
        """Omit sequential IDs so scenes authored before rule IDs keep their bytes."""
        n = len(self.rules)
        # Older SDK clients may construct a fresh scene by filling the rule list.
        if not self.rule_ids and self.next_rule_id == 1:
            return f" {len(self.lamps)}" if self.lamps else ""
        check(len(self.rule_ids) == n, "The rule table and rule IDs differ in length.")
        if self.next_rule_id == n + 1 and self.rule_ids == list(range(1, n + 1)):
            return f" {len(self.lamps)}" if self.lamps else ""
        return " " + " ".join(map(str, (len(self.lamps), self.next_rule_id, *self.rule_ids)))

    def setting_values(self):
        values = [c.save(self.settings[c.name]) for c in tables().settings]
        return values + [0] * (SETTING_COLUMNS - len(values))

    def rows(self):
        """Component, rule and text rows, in file order after the placements."""
        t = tables()
        for ident in sorted(self.components):
            yield " ".join(map(str, [ident, *(c.save(self.components[ident][c.name]) for c in t.components)]))
        for rule in self.rules:
            yield " ".join(str(c.save(rule[c.name])) for c in t.rules)
        for index in sorted(self.texts):
            yield f"{index} {self.texts[index].replace(' ', '~')}"
        yield from self.lamp_rows()
        yield from self.system_rows()

    def system_rows(self):
        t = tables()
        for name in t.systems:
            if rows := self.systems.get(name):
                yield f"@{name} {len(rows)}"
                for row in rows:
                    yield " ".join(str(c.save(row[c.name])) for c in t.columns(name))

    def lamp_rows(self):
        for ident in sorted(self.lamps):
            yield " ".join(map(str, [ident, *(c.save(self.lamps[ident][c.name]) for c in tables().lamps)]))

    def describe(self):
        """Every setting, but only the changed fields of a component or rule. An agent rereads this often."""
        t = tables()
        plain, empty = t.defaults("components"), t.defaults("rules")
        dark = t.defaults("lamps")
        return {"settings": self.settings,
                **({"systems": {name: rows[0] if not t.systems[name]["key"] else rows for name, rows in self.systems.items()}} if self.systems else {}),
                **({"lamps": [{"id": i, "colour": row["colour"], **changed(row, dark)} for i, row in sorted(self.lamps.items())]} if self.lamps else {}),
                "components": [{"id": i, "role": c["role"], **changed(c, plain)}
                               for i, c in sorted(self.components.items())],
                "rules": [{"index": i, "rule_id": self.rule_ids[i], "event": r["event"], "action": r["action"], **changed(rule_view(r), empty),
                           **({"value": t.bursts[r["value"]]} if r["action"] == "particle_burst"
                              and 0 <= r["value"] < len(t.bursts) else {})}
                          for i, r in enumerate(self.rules)],
                "texts": [{"index": i, "name": text_name(i), "value": text}
                          for i, text in sorted(self.texts.items())],
                # What a second language still leaves in English.
                **({"menu_words_left": left} if (left := self.menu_words_left()) else {})}

    def menu_words_left(self):
        if not self.texts.get(2 * TEXT_SET - 1):
            return {}
        return {str(i): text_name(i) for i in range(MENU_TEXT + 1, TEXTS, 2) if i not in self.texts}

    def apply(self, op, placed, added):
        """One typed gameplay operation. finish settles the references to placements."""
        t, kind = tables(), op["op"]
        if kind in ("rule", "rule_remove") and "rule_id" in op:
            check(op["index"] < len(self.rule_ids) and self.rule_ids[op["index"]] == op["rule_id"],
                  f"Rule ID {op['rule_id']} is not at index {op['index']}. Inspect this level and retry.")
        if kind in t.systems:
            return self.change_system(kind, op, placed, added)
        if kind == "game":
            fields = resolve(op, ("shot", "held"), added)
            self.settings.update(t.canonical("settings", {k: fields[k] for k in self.settings if k in fields}))
        elif kind in ("component", "component_remove"):
            fields = resolve(op, ("id", "link"), added)
            ident = fields["id"]
            check(ident in placed, f"Unknown placement ID {ident}. Add the placement first.")
            if kind == "component_remove":
                check(ident in self.components, f"Placement {ident} has no component.")
                del self.components[ident]
                return
            check(ident in self.components or "role" in op, f"Placement {ident} has no component yet. Give it a role.")
            row = self.components.setdefault(ident, t.defaults("components"))
            row.update(t.canonical("components", {k: fields[k] for k in row if k in fields}))
        elif kind in ("lamp", "lamp_remove"):
            fields = resolve(op, ("id",), added)
            ident = fields["id"]
            check(ident in placed, f"Unknown placement ID {ident}. Add the placement first.")
            if kind == "lamp_remove":
                check(self.lamps.pop(ident, None), f"Placement {ident} has no lamp.")
                return
            row = self.lamps.setdefault(ident, t.defaults("lamps"))
            row.update(t.canonical("lamps", {k: fields[k] for k in row if k in fields}))
        elif kind == "rule":
            index, count = op["index"], len(self.rules)
            fields = resolve(op, ("subject", "object"), added)
            check(index <= count, f"There are {count} rules. Use index {count} to append.")
            if index == count:
                check({"event", "action"} <= op.keys(), "A new rule needs an event and an action.")
                check(self.next_rule_id < 2147483647, "This scene has used up its rule IDs.")
                self.rules.append(t.defaults("rules"))
                self.rule_ids.append(self.next_rule_id)
                self.next_rule_id += 1
            row = self.rules[index]
            action = fields.get("action", row["action"])
            event = fields.get("event", row["event"])
            if event != row["event"] and {event, row["event"]} <= OFFER_EVENTS:
                # Another good or a free choice at the same place.
                fields = {"count": max(1, row["count"]) if event in PAID_EVENTS else 0, **fields}
            elif event != row["event"] and (event in ITEM_EVENTS | OFFER_EVENTS or row["event"] in ITEM_EVENTS | OFFER_EVENTS
                                         or {event, row["event"]} & {"landing", "footstep"}):
                fields = {"subject": 0, "count": int(event in ITEM_EVENTS | PAID_EVENTS), **fields}
            if event == "landing":
                check(0 <= fields.get("count", row["count"]) <= 400,
                      "Minimum landing speed is 0..400 tenths of a metre per second.")
            if event == "footstep":
                check(0 <= fields.get("count", row["count"]) <= 2,
                      "Use count 0 for both feet, 1 for left or 2 for right.")
            if event in ITEM_EVENTS:
                check(1 <= fields.get("count", row["count"]) <= 9999,
                      "An inventory rule needs a count from 1 to 9999.")
            if event in OFFER_EVENTS:
                price = fields.get("count", row["count"])
                check(1 <= price <= 9999 if event in PAID_EVENTS else price == 0,
                      "A price is a count from 1 to 9999. choose and choose_once are free, so leave count out.")
                check(6 <= fields.get("text", row["text"]) <= 31,
                      "An offer needs words. Give it the index of a message from 6 to 31, such as 'Potion: heals one heart'.")
            if action in WORLD_ACTIONS:
                check("value" not in op, f"Use square [rx,rz] instead of value for {action}.")
                if row["action"] not in WORLD_ACTIONS:
                    check("object" in op and "square" in op, "Choose a streamed object ID and its square [rx,rz].")
                check(fields.get("object", row["object"]) > 0, "Choose the placement ID of scenery in a square.")
                if "square" in op:
                    fields = {**fields, "value": scenery_value(op["square"])}
            else:
                check("square" not in op, "Only remove_scenery and restore_scenery use square.")
            fields = switched(row["action"], action, fields)
            fields = t.burst_value(fields, action)
            if action in STORY_ACTIONS:
                check(fields.get("object", row["object"]) == 0, "Lighting affects the whole scene. Use object 0.")
                amount = fields.get("value", row["value"])
                if action == "flash":
                    check(amount == 0, "A flash has no duration. Use value 0.")
                else:
                    check(type(amount) is int and 0 <= amount <= 9999, "Use 0..9999 tenths of a second for a lighting fade.")
            row.update({k: fields[k] for k in row if k in fields})
            if "to" in op:
                check(op["to"] < len(self.rules), f"Move to an index from 0 to {len(self.rules) - 1}.")
                for sequence in (self.rules, self.rule_ids):
                    sequence.insert(op["to"], sequence.pop(index))
        elif kind == "rule_remove":
            check(op["index"] < len(self.rules), f"There are {len(self.rules)} rules. No rule {op['index']}.")
            del self.rules[op["index"]]
            del self.rule_ids[op["index"]]
        elif kind == "rules_clear":
            self.rules.clear()
            self.rule_ids.clear()
        else:
            index, text = text_slot(op), op["value"]
            check(len(text) <= t.text_limit(index), f"Text {index} is limited to {t.text_limit(index)} characters.")
            if text:
                self.texts[index] = text
            else:
                self.texts.pop(index, None)

    def change_system(self, name, op, placed, added):
        """One row of an optional system. A system with one row has no key."""
        t = tables()
        system, columns = t.systems[name], t.columns(name)
        fields = resolve(op, tuple(c.name for c in columns if c.kind == "id"), added)
        rows, key = self.systems.get(name, []), system["key"]
        if key == "id":
            check(fields["id"] in placed, f"Unknown placement ID {fields['id']}. Add the placement first.")
            at = next((i for i, r in enumerate(rows) if r["id"] == fields["id"]), len(rows))
        elif name == "ground":
            # Each layer has one row, so the layer names it.
            at = next((i for i, r in enumerate(rows) if r["layer"] == op["layer"]), len(rows))
            check(at < len(rows) or not op.get("remove"), f"The ground has no picture for {op['layer']}.")
            check(at < len(rows) or op.get("remove") or "slot" in op, f"Give slot, the model whose picture {op['layer']} shows. "
                  "A picture in imports/ becomes one with project_add_asset asset=project_file.")
        else:
            at = op["index"] if key else 0
        check(at <= len(rows), f"@{name} has {len(rows)} rows. Use index {len(rows)} to append.")
        if op.get("remove"):
            check(at < len(rows), f"There is no such row of {name}.")
            del rows[at]
        else:
            if at == len(rows):
                check(len(rows) < system["most"], f"A scene has at most {system['most']} rows of {name}.")
                missing = [c.name for c in columns if c.required and c.name not in op]
                check(not missing, f"A new row of {name} needs {', '.join(missing)}.")
                rows.append(t.defaults(name))
            rows[at].update(t.canonical(name, {k: fields[k] for k in rows[at] if k in fields}))
            if key == "id":
                rows.sort(key=lambda r: r["id"])
        self.systems[name] = rows
        self.systems = {n: self.systems[n] for n in t.systems if self.systems.get(n)}

    def copy(self, news):
        """Copied placements act like the originals. news maps an ID to the ID of its copy."""
        for old, new in news.items():
            if old in self.components:
                row = self.components[old]
                self.components[new] = {**row, "link": news.get(row["link"], row["link"])}
            if old in self.lamps:
                self.lamps[new] = dict(self.lamps[old])
        t = tables()
        for name, rows in self.systems.items():
            if t.systems[name]["key"] == "id":
                links = [c.name for c in t.columns(name) if c.kind == "id"]
                rows += [{**r, **{k: news.get(r[k], r[k]) for k in links}} for r in rows if r["id"] in news]
                rows.sort(key=lambda r: r["id"])
            else:
                # A row of a list belongs to the first placement that it names, as a joint to what it holds.
                links = [c.name for c in t.columns(name) if c.kind == "id"]
                rows += [{**r, **{k: news.get(r[k], r[k]) for k in links}} for r in rows if links and r[links[0]] in news]
            check(len(rows) <= t.systems[name]["most"], f"A scene has at most {t.systems[name]['most']} rows of {name}.")

    def forget(self, ident):
        """A component leaves with its placement, and links to it become 0, see systems_forget in play."""
        self.components.pop(ident, None)
        self.lamps.pop(ident, None)
        t = tables()
        for name in list(self.systems):
            links = [c for c in t.columns(name) if c.kind == "id"]
            needs = [c.name for c in links if c.low > 0 or (name, c.name) == ("joints", "b")]
            self.systems[name] = [{**r, **{c.name: 0 for c in links if r[c.name] == ident}}
                                  for r in self.systems[name] if all(r[k] != ident for k in needs)]
            if not self.systems[name]:
                del self.systems[name]
        for row in self.components.values():
            if row["link"] == ident:
                row["link"] = 0
        for name in ("shot", "held"):
            if self.settings[name] == ident:
                self.settings[name] = 0

    def finish(self, operations, placed, added, removed):
        """Check the references this batch made, once it is complete.

        Older dangling references stay readable. bin/play reports them, and an
        agent can only repair a scene that it can still open.
        """
        ruled = False
        for op in operations:
            ruled = ruled or op["op"] == "rule"
            if op["op"] in ("component", "game"):
                for field in ("link", "shot", "held"):
                    target = resolve(op, (field,), added).get(field, 0)
                    check(not target or target in placed, f"{field} {target} is not a placement in this scene.")
        for i, rule in enumerate(self.rules):
            for field in ("subject", "object"):
                target = rule[field] if names_placement(rule, field) else 0
                check(target not in removed,
                      f"Rule {i} still uses removed placement {target}. Edit or remove that rule in the same batch.")
                actor = field == "subject" and rule["event"] in ACTOR_EVENTS and "streaming" in self.systems
                check(not ruled or not target or target in placed or actor,
                      f"Rule {i} {field} {target} is not a placement in this scene.")
        if ruled or any(op["op"] == "effects" for op in operations):
            known = {row["effect"] for row in self.systems.get("effects", [])}
            for i, rule in enumerate(self.rules):
                number = rule["value"] - PRESETS if rule["action"] == "particle_burst" else 0
                check(number <= 0 or number in known, f"Rule {i} starts effect {number}, and no row of effects describes it. "
                      f"Add {{\"op\":\"effects\",\"index\":{len(known)},\"effect\":{number}}} in the same batch, or choose a preset.")


def stream_rows(op):
    """The points of a stream as (x, z, width, depth) in 0.1 m."""
    check(op.get("through"), "A stream needs through, a list of points such as [[-20,0],[0,4],[20,0]].")
    out = []
    for p in op["through"]:
        check(len(p) != 3, "A point is [x,z] or [x,z,width,depth].")
        row = [round(p[0] * 10), round(p[1] * 10), round(p[2]) if len(p) > 2 else op.get("width", 60), round(p[3]) if len(p) > 2 else op.get("depth", 12)]
        check(max(map(abs, row[:2])) <= 18000, "A stream stays within 1800 m of the middle.")
        check(5 <= row[2] <= 1000 and 2 <= row[3] <= 60, f"Width {row[2]} or depth {row[3]} is out of range. In 0.1 m a width is 5 to 1000 and a depth 2 to 60.")
        check(not out or out[-1][:2] != row[:2], f"Two points in a row are both at {p[0]}, {p[1]}. Remove one.")
        out.append(row)
    return out


def dug(scene, operations):
    """The operations with every stream written out as what it is made of: rows of beds and water, and a zone to hold them."""
    if not any(op["op"] == "stream" for op in operations):
        return operations
    out, have = [], {n: list(r) for n, r in (scene.game.systems if scene.game else {}).items()}
    beds, basins, news = [r["stream"] for r in have.get("beds", [])], {r["id"]: r for r in have.get("water", []) if r["part"] == "basin"}, 0
    old, made = {p["id"]: p.get("group") for p in scene.instances}, set()
    for i, op in enumerate(operations):
        if op["op"] != "stream":
            news += len(op["ids"]) if op["op"] == "copy" else op["op"] == "add"
            if op["op"] == "remove":
                old.pop(op["id"], None)
            if op["op"] in ("remove", "component_remove") or op["op"] == "water" and op.get("remove"):
                basins.pop(op["id"], None)  # Its cells are free for what follows
            out.append(op)
            continue
        try:
            number = op.get("number")
            if number is None:
                check(not op.get("remove"), "Say which stream to fill in: number, as in the rows of beds.")
                number = next((n for n in range(8) if n not in beds), None)
                check(number is not None, "A scene has at most 8 streams and ponds. Remove one, or dig one again with its number.")
            else:
                check(number in beds or not op.get("remove"), f"There is no stream {number}.")
                check(number not in made, f"Stream {number} was dug in this very call. Once is enough.")
            mine = f"Stream/{number}"
            for ident in [k for k, group in old.items() if group == mine]:
                out.append({"op": "remove", "id": ident})
                old.pop(ident)
                basins.pop(ident, None)
            for at in reversed([k for k, n in enumerate(beds) if n == number]):
                out.append({"op": "beds", "index": at, "remove": True})
                del beds[at]
            made.add(number)
            if op.get("remove"):
                continue
            rows, level = stream_rows(op), op.get("level", -2)
            check(len(beds) + len(rows) <= 46, f"All streams together have at most 46 points. {46 - len(beds)} are left.")
            least = min(r[3] for r in rows)
            check(-level * 10 <= least * 6, f"With the water at {level} a depth of {least} is too little: rough banks could fall dry. Use a depth of at least {math.ceil(-level / .6)} or a higher level.")
            for r in rows:
                out.append({"op": "beds", "index": len(beds), "stream": number, "x": r[0], "z": r[1], "width": r[2], "depth": r[3], "rough": op.get("rough", 40)})
                beds.append(number)
            # The basin lies around it all, in cells as small as there are left.
            far = [0.75 * r[2] + 5 for r in rows]
            low = [min(r[k] - f for r, f in zip(rows, far)) for k in (0, 1)]
            high = [max(r[k] + f for r, f in zip(rows, far)) for k in (0, 1)]
            centre = [round((a + b) / 20) for a, b in zip(low, high)]
            half = [max(b - c * 10, c * 10 - a) for a, b, c in zip(low, high, centre)]
            left = 2048 - sum((r["width"] // r["grid"]) * (r["length"] // r["grid"]) for r in basins.values())
            sides = lambda grid: [max(1, math.ceil(2 * h / grid)) for h in half]
            grid = next((g for g in range(5, 81) if math.prod(sides(g)) <= left), None)
            check(grid and max(sides(grid)) * grid <= 5120, "This stream is too long for one basin, or other water has used up the cells. "
                  "All water has 2048 cells of up to 8 m, and a basin is at most 512 m long. Make it shorter or two of them.")
            check(grid <= max(10, min(r[2] for r in rows) // 2), f"With {left} cells left the water could only be told apart every {grid / 10:g} m, too coarse "
                  f"for a stream {min(r[2] for r in rows) / 10:g} m wide. Make it shorter or wider, or split it in a straighter part and a rest.")
            def put(x, z, name, size=1):
                nonlocal news
                news += 1
                out.append({"op": "add", "slot": 0, "x": x, "z": z, "height": size, "yaw": 0, "name": name, "group": mine})
                out.append({"op": "component", "id": -news, "role": "zone"})
                return -news
            basin = put(*centre, f"Stream {number}")
            width, length = (n * grid for n in sides(grid))
            row = {"part": "basin", "width": width, "length": length, "grid": grid, "level": level, **({"tint": op["tint"]} if "tint" in op else {})}
            out.append({"op": "water", "id": basin, **row})
            basins[f"new {number}"] = row
            # About a third of a metre in a second, through half of width by depth.
            flow = op.get("flow", max(1, round(sum(r[2] * r[3] for r in rows) / len(rows) / 60)) if len(rows) > 1 else 0)
            if flow:
                check(len(rows) > 1, "A pond has no flow. Give a stream two points or more.")
                flow = min(flow, 200)
                for part, r, name in (("source", rows[0], "Spring"), ("drain", rows[-1], "Mouth")):
                    out.append({"op": "water", "id": put(round(r[0] / 10), round(r[1] / 10), name, 4 if r[2] >= 40 else 2), "part": part, "flow": flow,
                                "level": min(0, level + 2) if part == "source" else level - 2})
        except ValueError as error:
            raise ValueError(f"operations[{i}]: {error}") from None
    return out


def rule_view(row):
    """Coordinates are the public form. The numeric value is for the file and simulation."""
    if row.get("action") not in WORLD_ACTIONS:
        return row
    result = dict(row)
    number = result.pop("value")
    result["square"] = [number % 64 - 32, number // 64 - 32]
    return result


def scenery_value(square):
    x, z = square
    return (z + 32) * 64 + x + 32


def names_placement(rule, field):
    return rule["event"] in SUBJECT_IDS if field == "subject" else rule["action"] in OBJECT_IDS


def changed(record, base):
    return {k: v for k, v in record.items() if v != base.get(k)}


def resolve(op, fields, added):
    """Turn a negative ID into the one its add received in this very batch."""
    if all(op.get(f, 0) >= 0 for f in fields):
        return op
    out = dict(op)
    for field in fields:
        n = out.get(field, 0)
        if n < 0:
            check(-n <= len(added), f"{field} {n} names addition {-n}, but this batch has added {len(added)} "
                                    "placements so far. Put the add first.")
            out[field] = added[-n - 1]
    return out


def delta(old, new):
    """Reviewable changes. Values are [before, after], and a missing record reads as empty fields."""
    t = tables()
    old, new = old or Game(), new or Game()

    def pair(a, b):
        return {k: [a.get(k, ""), b.get(k, "")] for k in {**a, **b} if a.get(k) != b.get(k)}

    def rows(a, b, section, always):
        # Show a new or removed record without its defaults, and an edit with both values.
        if a and b:
            return pair(a, b)
        base = t.defaults(section)
        return pair(*({k: v for k, v in row.items() if k in always or v != base.get(k)} for row in (a, b)))

    before, after = (dict(zip(g.rule_ids, g.rules)) for g in (old, new))
    rule_changes = []
    for key in before.keys() | after.keys():
        i = old.rule_ids.index(key) if key in before else None
        j = new.rule_ids.index(key) if key in after else None
        if i != j or before[key] != after[key]:
            rule_changes.append({"rule_id": key, "index": i if j is None else j, "from_index": i, "to_index": j,
                                 "fields": rows(rule_view(before.get(key, {})), rule_view(after.get(key, {})), "rules", ("event", "action"))})
    found = {
        "components": [{"id": i, "fields": rows(old.components.get(i, {}), new.components.get(i, {}),
                                               "components", ("role",))}
                       for i in sorted(old.components.keys() | new.components.keys())
                       if old.components.get(i) != new.components.get(i)],
        "lamps": [{"id": i, "fields": rows(old.lamps.get(i, {}), new.lamps.get(i, {}), "lamps", ("colour",))}
                  for i in sorted(old.lamps.keys() | new.lamps.keys()) if old.lamps.get(i) != new.lamps.get(i)],
        "systems": [{"system": name, "before": old.systems.get(name, []), "after": new.systems.get(name, [])}
                    for name in t.systems if old.systems.get(name) != new.systems.get(name)],
        "game": pair(old.settings, new.settings),
        "rules": sorted(rule_changes, key=lambda r: (r["index"], r["rule_id"])),
        "texts": [{"index": i, "value": [old.texts.get(i, ""), new.texts.get(i, "")]}
                  for i in sorted(old.texts.keys() | new.texts.keys()) if old.texts.get(i) != new.texts.get(i)],
    }
    return {k: v for k, v in found.items() if v}


def aligned(base, current):
    """True if peers only edited rules in place or appended more. Rule indexes then keep their meaning."""
    return len(current) >= len(base) and not any(
        now != row and any(now == other for k, other in enumerate(base) if k != j)
        for j, (row, now) in enumerate(zip(base, current)))


def retarget(base, current, operations):
    """Rewrite the rule indexes of a rebased batch. Its new rules land after those that peers added."""
    if not any(op["op"].startswith("rule") for op in operations):
        return operations
    seen, live = (g.rule_ids.copy() if g else [] for g in (base, current))
    out = []
    for n, op in enumerate(operations):
        if op["op"] in ("rule", "rule_remove"):
            index = op["index"]
            if op["op"] == "rule" and index == len(seen):
                seen.append(-n - 1)
                live.append(-n - 1)
            check(index < len(seen), f"operations[{n}]: There are {len(seen)} rules at this point. No rule {index}.")
            check(seen[index] in live, f"operations[{n}]: Rule ID {seen[index]} is no longer present.")
            op = {**op, "index": live.index(seen[index])}
            if op["op"] == "rule_remove":
                live.remove(seen.pop(index))
            elif "to" in op:
                check(seen == live, "Rules moved in the meantime. Inspect and move again.")
                live.insert(op["to"], live.pop(index))
                seen.insert(op["to"], seen.pop(index))
        elif op["op"] == "rules_clear":
            seen.clear()
            live.clear()
        out.append(op)
    return out


def conflicts(old, new, placed, live, operations, fields):
    """Yield what a rebase cannot settle. Different fields of one component merge."""
    t = tables()
    old, new = old or Game(), new or Game()
    seen = [("old", i) for i in range(len(old.rules))]
    kept = old.rule_ids == new.rule_ids[:len(old.rules)] and aligned(old.rules, new.rules)

    def target(where, field, ident):
        if ident > 0 and (ident not in placed or ident not in live):
            yield {**where, "field": field, "target": ident,
                   "reason": "removed_by_peer" if ident in placed else "absent_from_base"}

    for op in operations:
        kind = op["op"]
        if kind == "game":
            yield from fields({"scope": "game"}, old.settings, new.settings, t.canonical("settings", op))
            yield from target({"scope": "game"}, "shot", op.get("shot", 0))
            yield from target({"scope": "game"}, "held", op.get("held", 0))
        elif kind in ("component", "component_remove"):
            ident = op["id"]
            where = {"scope": "component", "id": ident}
            before, now = old.components.get(ident), new.components.get(ident)
            if ident > 0 and ident not in placed:
                yield {"id": ident, "reason": "absent_from_base"}
            elif ident > 0 and ident not in live:
                yield {"id": ident, "reason": "removed_by_peer"}
            elif kind == "component_remove":
                if before != now:
                    yield {**where, "reason": "edited_by_peer"}
            elif before and not now:
                yield {**where, "reason": "component_removed_by_peer"}
            else:
                yield from fields(where, before or {}, now or {}, t.canonical("components", op))
                yield from target(where, "link", op.get("link", 0))
        elif kind in t.systems:
            key = t.systems[kind]["key"]
            a, b = old.systems.get(kind, []), new.systems.get(kind, [])
            where = {"scope": kind, **{k: op[k] for k in ("id", "index") if k in op}}
            for column in t.columns(kind):
                if column.kind == "id" and column.name in op:
                    yield from target(where, column.name, op[column.name])
            if key == "index":
                # These rows have no identity of their own, so an edit by a peer is settled by a person.
                if a != b:
                    yield {**where, "reason": "edited_by_peer"}
                continue
            before, now = (next((r for r in rows if not key or r["id"] == op["id"]), None) for rows in (a, b))
            if op.get("remove"):
                if before != now:
                    yield {**where, "reason": "edited_by_peer"}
            elif before and not now:
                yield {**where, "reason": "removed_by_peer"}
            else:
                yield from fields(where, before or {}, now or {}, t.canonical(kind, {k: v for k, v in op.items() if k not in ("op", "id")}))
        elif kind == "copy":
            for ident in op["ids"]:
                if old.components.get(ident) != new.components.get(ident):
                    yield {"scope": "component", "id": ident, "reason": "edited_by_peer"}
        elif kind in ("lamp", "lamp_remove"):
            ident = op["id"]
            where = {"scope": "lamp", "id": ident}
            before, now = old.lamps.get(ident), new.lamps.get(ident)
            if ident > 0 and ident not in placed:
                yield {"id": ident, "reason": "absent_from_base"}
            elif ident > 0 and ident not in live:
                yield {"id": ident, "reason": "removed_by_peer"}
            elif kind == "lamp_remove" or (before and not now):
                if before != now:
                    yield {**where, "reason": "edited_by_peer"}
            else:
                yield from fields(where, before or {}, now or {}, t.canonical("lamps", op))
        elif kind in ("rule", "rule_remove"):
            index = op["index"]
            where = {"scope": "rule", "index": index}
            if kind == "rule" and index == len(seen):
                seen.append(("new", index))
            if index >= len(seen):
                yield {**where, "reason": "absent_from_base"}
                continue
            origin, at = seen[index]
            row = old.rules[at] if origin == "old" else {}
            ident = old.rule_ids[at] if origin == "old" else None
            if "rule_id" in op and op["rule_id"] != ident:
                yield {**where, "reason": "wrong_rule_id"}
            if kind == "rule":
                view = {**row, **op}
                if "square" in op:
                    op = {**op, "value": scenery_value(op["square"])}
                op = switched(row.get("action"), view.get("action"), op)
                if isinstance(op.get("value"), str) and op["value"] in t.bursts:
                    op = {**op, "value": t.bursts.index(op["value"])}
                for field in ("subject", "object"):
                    if field in op and {"event", "action"} <= view.keys() and names_placement(view, field):
                        yield from target(where, field, op[field])
            match = new.rules[new.rule_ids.index(ident)] if ident in new.rule_ids else None
            if "to" in op and old.rule_ids != new.rule_ids:
                yield {**where, "reason": "rules_reordered"}
            elif origin == "old" and not kept and "rule_id" not in op:
                yield {**where, "reason": "rules_reordered"}
            elif origin == "old" and match is None:
                yield {**where, "reason": "removed_by_peer"}
            elif origin == "old" and (row != match if kind == "rule_remove" else
                                      any(row[k] != match[k] for k in ("event", "action"))):
                # A changed event or action changes the meaning of its parameters.
                yield {**where, "reason": "edited_by_peer"}
            elif origin == "old":
                yield from fields(where, row, match, op)
            if kind == "rule_remove":
                seen.pop(index)
            elif "to" in op:
                seen.insert(op["to"], seen.pop(index))
        elif kind == "rules_clear":
            seen = []
            if old.rules != new.rules or old.rule_ids != new.rule_ids:
                yield {"scope": "rule", "reason": "edited_by_peer"}
        elif kind == "text":
            index = text_slot(op)
            yield from fields({"scope": "text", "index": index}, {"value": old.texts.get(index, "")},
                              {"value": new.texts.get(index, "")}, op)
        elif kind == "remove" and op["id"] in live:
            # A peer may have linked a key or the player's shot to something this batch deletes.
            ident = op["id"]
            users = [i for i, c in new.components.items()
                     if c["link"] == ident != old.components.get(i, {}).get("link")]
            users += [name for name in ("shot", "held") if new.settings[name] == ident != old.settings[name]]
            if users:
                yield {"id": ident, "reason": "linked_by_peer", "by": users[:8]}
            if old.components.get(ident) != new.components.get(ident):
                yield {"scope": "component", "id": ident, "reason": "edited_by_peer"}
