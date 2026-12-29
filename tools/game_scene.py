"""Gameplay sections of a PARALLAX 6 scene: typed records, file rows and operations.

PLAY.md is the contract. Every range, default, name and unit comes from the SDK's
own `bin/play schema`, so this file never disagrees with the runtime. JSON uses
names for enumerations, lists for bit sets and #RRGGBB for colours. Whether a game
can be won is decided by bin/play, never here.
"""
import json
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
KINDS = ("component", "component_remove", "game", "rule", "rule_remove", "rules_clear", "text", "lamp", "lamp_remove")
SLOTS, RULES, TEXTS, SETTING_COLUMNS = 24, 64, 41, 48
TEXT_NAMES = ("title", "goal", "hint", "win", "lose", "instructions")
HUD_TEXTS = {32: "counter", 33: "goal_open", 34: "touch_hint", 35: "damage_tip", 36: "time_tip",
             **{37+i: f"item_{slot}" for i, slot in enumerate("abcd")}}
# Rows that name a placement. In other rows the same column is a plain number.
ITEM_EVENTS = {f"{op}_{slot}" for op in ("has", "spend") for slot in "abcd"}
ITEM_ACTIONS = {f"add_{slot}" for slot in "abcd"}
SUBJECT_IDS = ITEM_EVENTS | {"landing", "footstep", "collected", "opened", "pressed", "defeated", "entered", "health"}
OBJECT_IDS = {"open", "close", "show", "hide", "speed", "spawn", "teleport", "play", "loop", "stop", "particle_burst"}
REBUILD = "Build it with make bin/play, or install a current Parallax SDK."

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
        "event": "When", "subject": "ID, 0 any (health 0 player). Phase number. has_/spend_ zone, 0 anywhere. footstep/landing platform/zone, 0 other ground",
        "count": "Threshold or 0.1 s. has_/spend_ 1..9999 (default 1), once in row order. footstep 0 both, 1 left, 2 right. landing min 0.1 m/s",
        "action": "Then", "object": "Placement ID. 0 = Player for particle_burst, everywhere for play/loop/stop",
        "value": "Amount (add_ default +1), setting or burst preset (sparks). set_attack 0..4 none/dash/shoot/melee/stomp. "
                 "Sound number for play/loop/stop/music. stop 0 all loops. music 0 soundtrack, -1 silence", "text": "Text index for say"},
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
        self.note = ". ".join(filter(None, (self.unit and f"In {self.unit}", NOTES[section].get(self.name))))
        self.water = section == "settings" and self.name in ("wake_strength", "impact_spray")
        self.ripples = self.water and self.name == "wake_strength" and self.low <= -2
        self.initial = self.load(default)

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

    def defaults(self, section):
        return {c.name: list(c.initial) if c.kind == "bits" else c.initial for c in getattr(self, section)}

    def canonical(self, section, record):
        """The one form the scene stores, so that equal values compare equal."""
        table = {c.name: c for c in getattr(self, section)}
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
            out = {c.name: c.schema() for c in getattr(self, section)}
            if section == "rules" and self.bursts:
                value = out["value"]
                out["value"] = {"anyOf": [value, choice(*self.bursts)], "description": value.pop("description", "")}
            return out
        top = next(c.high for c in self.components if c.name == "link")
        handle = {**integer(-128, top),
                  "description": "ID. -1 first added, -2 second"}
        note = ("0..5 title/goal/hint/win/lose/instructions ("
                + "/".join(map(str, self.text_limits[:6])) + "). 6..31 say (80). 32 counter (40). "
                "33 goal_open (60). 34 touch_hint (80, defaults to hint). 35/36 damage_tip/time_tip (56). 37..40 item_a..d (10)")
        return {
            "component": obj({"op": choice("component"), "id": handle, **fields("components")}, "op", "id"),
            "component_remove": obj({"op": choice("component_remove"), "id": handle}, "op", "id"),
            "lamp": obj({"op": {**choice("lamp"), "description": "16 active. High shows beams in fog over 20."},
                         "id": handle, **fields("lamps")}, "op", "id"),
            "lamp_remove": obj({"op": choice("lamp_remove"), "id": handle}, "op", "id"),
            "game": obj({"op": choice("game"), **fields("settings")}, "op"),
            "rule": obj({"op": choice("rule"), "index": {**integer(0, RULES - 1), "description": "Rule count appends. rule_id checks this row"},
                         "rule_id": integer(1, 2147483646), "to": {**integer(0, RULES - 1), "description": "Move to final index"},
                         "square": array(integer(-32, 31), 2, 2, description="remove_scenery: [rx,rz] for world object ID"),
                         **fields("rules")}, "op", "index"),
            "rule_remove": obj({"op": choice("rule_remove"), "index": integer(0, RULES - 1), "rule_id": integer(1, 2147483646)}, "op", "index"),
            "rules_clear": obj({"op": {**choice("rules_clear"), "description": "Clear all rules. Restart at 0"}}, "op"),
            "text": obj({"op": choice("text"), "index": {**integer(0, TEXTS - 1), "description": note},
                         "value": {**pattern(r"(?:[!-}](?:[ -}]{0,198}[!-}])?)?"),
                                   "description": "Printable ASCII without ~, no space at either end. Empty clears it"}},
                        "op", "index", "value"),
        }


_state = {"tables": None, "reason": None}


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

    def __bool__(self):
        return bool(self.components or self.rules or self.next_rule_id > 1 or self.texts or self.lamps or self.settings != tables().defaults("settings"))

    @classmethod
    def parse(cls, settings, components, rules, texts, ids, lamps=(), identity=()):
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
            check(re.fullmatch("[0-9]{1,2}", index) and last < int(index) < TEXTS and re.fullmatch("[!-~]+", token),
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

    def lamp_rows(self):
        for ident in sorted(self.lamps):
            yield " ".join(map(str, [ident, *(c.save(self.lamps[ident][c.name]) for c in tables().lamps)]))

    def describe(self):
        """Every setting, but only the changed fields of a component or rule. An agent rereads this often."""
        t = tables()
        plain, empty = t.defaults("components"), t.defaults("rules")
        dark = t.defaults("lamps")
        return {"settings": self.settings,
                **({"lamps": [{"id": i, "colour": row["colour"], **changed(row, dark)} for i, row in sorted(self.lamps.items())]} if self.lamps else {}),
                "components": [{"id": i, "role": c["role"], **changed(c, plain)}
                               for i, c in sorted(self.components.items())],
                "rules": [{"index": i, "rule_id": self.rule_ids[i], "event": r["event"], "action": r["action"], **changed(rule_view(r), empty),
                           **({"value": t.bursts[r["value"]]} if r["action"] == "particle_burst"
                              and 0 <= r["value"] < len(t.bursts) else {})}
                          for i, r in enumerate(self.rules)],
                "texts": [{"index": i, "name": TEXT_NAMES[i] if i < len(TEXT_NAMES) else HUD_TEXTS.get(i, "message"), "value": text}
                          for i, text in sorted(self.texts.items())]}

    def apply(self, op, placed, added):
        """One typed gameplay operation. finish settles the references to placements."""
        t, kind = tables(), op["op"]
        if kind in ("rule", "rule_remove") and "rule_id" in op:
            check(op["index"] < len(self.rule_ids) and self.rule_ids[op["index"]] == op["rule_id"],
                  f"Rule ID {op['rule_id']} is not at index {op['index']}. Inspect this level and retry.")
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
            if event != row["event"] and (event in ITEM_EVENTS or row["event"] in ITEM_EVENTS
                                         or {event, row["event"]} & {"landing", "footstep"}):
                fields = {"subject": 0, "count": int(event in ITEM_EVENTS), **fields}
            if event == "landing":
                check(0 <= fields.get("count", row["count"]) <= 400,
                      "Minimum landing speed is 0..400 tenths of a metre per second.")
            if event == "footstep":
                check(0 <= fields.get("count", row["count"]) <= 2,
                      "Use count 0 for both feet, 1 for left or 2 for right.")
            if event in ITEM_EVENTS:
                check(1 <= fields.get("count", row["count"]) <= 9999,
                      "An inventory rule needs a count from 1 to 9999.")
            if action == "remove_scenery":
                check("value" not in op, "Use square [rx,rz] instead of value for remove_scenery.")
                if row["action"] != action:
                    check("object" in op and "square" in op, "Choose a streamed object ID and its square [rx,rz].")
                check(fields.get("object", row["object"]) > 0, "Choose the placement ID of scenery in a square.")
                if "square" in op:
                    fields = {**fields, "value": scenery_value(op["square"])}
            else:
                check("square" not in op, "Only remove_scenery uses square.")
            if action != row["action"] and (row["action"] == "remove_scenery" or action in ITEM_ACTIONS or row["action"] in ITEM_ACTIONS
                                            or "particle_burst" in (action, row["action"])):
                fields = {"value": int(action in ITEM_ACTIONS), "object": 0, **fields}
            fields = t.burst_value(fields, action)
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
            index, text = op["index"], op["value"]
            check(len(text) <= t.text_limit(index), f"Text {index} is limited to {t.text_limit(index)} characters.")
            if text:
                self.texts[index] = text
            else:
                self.texts.pop(index, None)

    def copy(self, news):
        """Copied placements act like the originals. news maps an ID to the ID of its copy."""
        for old, new in news.items():
            if old in self.components:
                row = self.components[old]
                self.components[new] = {**row, "link": news.get(row["link"], row["link"])}
            if old in self.lamps:
                self.lamps[new] = dict(self.lamps[old])

    def forget(self, ident):
        """A component leaves with its placement, and links to it become 0."""
        self.components.pop(ident, None)
        self.lamps.pop(ident, None)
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
                check(not ruled or not target or target in placed,
                      f"Rule {i} {field} {target} is not a placement in this scene.")


def rule_view(row):
    """Coordinates are the public form. The numeric value is for the file and simulation."""
    if row.get("action") != "remove_scenery":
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
                if view.get("action") != row.get("action") and ("particle_burst" in (view.get("action"), row.get("action"))
                                                                or row.get("action") == "remove_scenery"):
                    op = {"value": 0, "object": 0, **op}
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
            index = op["index"]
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
