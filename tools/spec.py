"""Typed JSON records for the MCP tools. One published schema, one strict check.

Only the few JSON Schema features the tools publish are supported. Errors name
the exact entry, because an agent has to repair a batch from the message alone.
"""
import re


def obj(properties, *required):
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


def integer(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def number(low, high):
    return {"type": "number", "minimum": low, "maximum": high}


def choice(*values):
    return {"type": "string", "enum": list(values)}


def pattern(expr):
    return {"type": "string", "pattern": f"^{expr}$"}


def array(items, low, high, **extra):
    return {"type": "array", "minItems": low, "maxItems": high, "items": items, **extra}


BOOL = {"type": "boolean"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def nested(where, action, *args):
    """Prefix the entry an agent has to fix. Leave other exceptions alone."""
    try:
        return action(*args)
    except ValueError as error:
        if type(error) is not ValueError:
            raise
        raise ValueError(f"{where}: {error}") from None


def names(values):
    return ", ".join(str(v)[:40] for v in sorted(values, key=str))


def validate(data, spec):
    check(isinstance(data, dict), "Expected an object with fields. See tools/list.")
    extra, missing = data.keys() - spec["properties"].keys(), set(spec["required"]) - data.keys()
    check(not extra and not missing, "Missing or unknown fields. See tools/list."
          + (f" Unknown: {names(extra)}." if extra else "") + (f" Missing: {names(missing)}." if missing else ""))
    for key, v in data.items():
        value(key, v, spec["properties"][key])


# What a text looks like, for refusals only. The published list of tools stays short.
FORMS = {"moments": 'Use "title", "end", a tick such as "240", or with levels "2-240" and "1-card".',
         "size": 'Use a size such as "1920x1080".', "revision": "Take it from project_inspect.",
         "sha256": "Use the 64 hexadecimal digits of the file's SHA-256."}


def value(key, v, rule):
    if "anyOf" in rule:
        errors = []
        for option in rule["anyOf"]:
            try:
                return value(key, v, option)
            except ValueError as error:
                errors.append(str(error))
        raise ValueError(" Or ".join(errors))
    kind = rule["type"]
    if kind == "integer":
        check(type(v) is int and rule["minimum"] <= v <= rule["maximum"],
              f"{key} must be an integer in [{rule['minimum']}, {rule['maximum']}].")
    elif kind == "number":
        # Comparing also refuses NaN and infinity. math.isfinite would raise for an integer beyond any float.
        check(type(v) in (int, float) and rule["minimum"] <= v <= rule["maximum"],
              f"{key} must be a number in [{rule['minimum']}, {rule['maximum']}].")
    elif kind == "boolean":
        check(type(v) is bool, f"{key} must be a boolean.")
    elif kind == "string":
        hint = f"Use one of {', '.join(rule['enum'])}." if "enum" in rule else rule.get("description", "") or FORMS.get(key.split("[")[0], "")
        if type(v) in (int, float):
            hint = f'Write it as text, "{v}". {hint}'.strip()
        check(isinstance(v, str) and ("maxLength" not in rule or len(v) <= rule["maxLength"])
              and ("enum" not in rule or v in rule["enum"])
              and ("pattern" not in rule or re.fullmatch(rule["pattern"], v)), f"Invalid {key}. {hint}".strip())
    elif kind == "object" and rule["additionalProperties"]:
        # The owner of this record checks it. See project_character.
        check(isinstance(v, dict), f"{key} must be an object.")
    elif kind == "object":
        validate(v, rule)
    elif "oneOf" in rule["items"]:
        check(isinstance(v, list) and rule["minItems"] <= len(v) <= rule["maxItems"],
              f"Supply {rule['minItems']} to {rule['maxItems']} operations.")
        table = {s["properties"]["op"]["enum"][0]: s for s in rule["items"]["oneOf"]}
        for i, op in enumerate(v):
            nested(f"{key}[{i}]", operation, op, table)
    else:
        sequence(key, v, rule)


def sequence(key, v, rule):
    items, low, high = rule["items"], rule["minItems"], rule["maxItems"]
    sized = isinstance(v, list) and low <= len(v) <= high
    if key == "keys":
        check(sized and all(k in items["enum"] for k in v) and len(set(v)) == len(v),
              "Supply 1 to 4 distinct preview keys from tools/list, or omit keys to wait.")
    elif key == "ids":
        check(sized and all(type(i) is int and items["minimum"] <= i <= items["maximum"] for i in v)
              and len(set(v)) == len(v), "Supply 1 to 128 distinct placement IDs, pivot first.")
    elif items["type"] == "object":
        check(sized, f"{key}: Supply {low} to {high} typed records.")
        for i, record in enumerate(v):
            nested(f"{key}[{i}]", validate, record, items)
    else:
        check(sized, f"{key} must be a list of {low} to {high} values.")
        for i, entry in enumerate(v):
            value(f"{key}[{i}]", entry, items)
        check(not rule.get("uniqueItems") or len({str(i) for i in v}) == len(v), f"{key} repeats a value.")


CHANGES = {"edit", "material", "light", "component", "game", "rule"}
NONZERO = {"copy": ("dx", "dz"), "transform": ("turns", "dx", "dz")}


def operation_requirements(kind, spec):
    if kind in CHANGES:
        return {"change_one_of": [k for k in spec["properties"] if k not in spec["required"] and k != "rule_id"]}
    if kind in NONZERO:
        return {"nonzero_one_of": list(NONZERO[kind])}
    return {}


def operation(op, table):
    kind = op.get("op") if isinstance(op, dict) else None
    check(isinstance(kind, str) and kind in table, f"Unknown operation. Use one of {', '.join(table)}.")
    spec = table[kind]
    try:
        validate(op, spec)
        if kind in CHANGES:
            check(op.keys() - set(spec["required"]) - {"rule_id"}, f"{kind} needs a changed field.")
        if kind in NONZERO:
            check(any(op.get(k) for k in NONZERO[kind]),
                  "A copy needs a place of its own. Give a nonzero dx or dz." if kind == "copy"
                  else "Transform needs nonzero turns, dx or dz.")
    except ValueError as error:
        # A full tools/list can be truncated by the client. Point to a bounded
        # lookup, even when the request contains hundreds of unknown fields.
        detail = str(error)
        if len(detail) > 440:
            detail = detail[:437] + "..."
        raise ValueError(f'{detail} See project_inspect with operation="{kind}" for fields and units.') from None
