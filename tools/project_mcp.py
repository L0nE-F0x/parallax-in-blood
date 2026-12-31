"""Confined, revision-checked scene editing for local stdio clients.

Only the SDK supplies executables. An edit validates a private data-only copy
in the actual player and swaps one file under the project directory lock.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from difflib import get_close_matches
import copy
import errno
import hashlib
import heapq
from itertools import zip_longest
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time

if __package__:
    from .player import levels, publish
    from .spec import operation_requirements
    from .spec import BOOL, array, check, choice, integer, names, nested, number, obj, pattern, validate
    from . import game_scene, model_kit, project_review as review, sounds
else:
    from player import levels, publish
    from spec import operation_requirements
    from spec import BOOL, array, check, choice, integer, names, nested, number, obj, pattern, validate
    import game_scene
    import model_kit
    import project_review as review
    import sounds


NAME = r"[A-Za-z][A-Za-z0-9_-]{0,126}"
# In a game with several levels a scene snapshot ends in eight digits that stand for its file.
SNAPSHOT = r"[0-9]{19}-[a-f0-9]{12}(?:-[a-f0-9]{8})?\.(?:pxs|pxw|json)"
BASELINE = r"[0-9]{19}-[a-f0-9]{64}\.pxb"
# A small scene uses the first 24. Things in squares can use all of them, see WORLD.md.
KEYS = ["model", "second", *(f"asset{i}" for i in range(2, 512))]
SLOT = integer(0, game_scene.SLOTS - 1)
MODEL_SLOT = integer(0, 511)  # A large world shows more models than a scene.
IDENTIFIER = integer(1, 2147483646)
LOCATION = {"x": integer(-1850, 1850), "z": integer(-1850, 1850),
            "height": integer(1, 100), "yaw": integer(0, 359), "slot": SLOT}
# What an operation may say. A scene keeps whole metres within 1850 m, and the squares of a large world take all of it.
ANYWHERE = {"x": number(-4160, 4159.99), "z": number(-4160, 4159.99), "height": number(0.01, 200), "yaw": number(0, 359.9),
            "slot": integer(0, 511)}
FREELY = {"y": {**number(-50, 500), "description": "Foot height. Next 5 fields also large-world scenery only"},
          "pitch": number(-180, 180), "roll": number(-180, 180), "solid": BOOL, "shadow": BOOL, "hidden": BOOL,
          "acts": {**integer(-128, 2147483646), "description": "Let it act: ID of the scene template it copies near the player. Saves remember it. 0: scenery"}}
SEGMENT = r"[A-Za-z0-9](?:[A-Za-z0-9_ -]*[A-Za-z0-9_-])?"
LABELS = {
    "name": {**pattern(f"(?:{SEGMENT})?"), "maxLength": 24,
             "description": "Name, 24 ASCII max. Empty clears."},
    "group": {**pattern(f"(?:{SEGMENT}(?:/{SEGMENT}){{0,2}})?"), "maxLength": 39,
              "description": "Town/Harbor. Case matters. 3 levels, 39 ASCII. Empty clears."},
}
LIGHT = {"exposure": integer(-20, 20), "sun": integer(0, 10),
         "cover": {**integer(0, 10), "description": "Cloud tenths. Values 4-10 soften distant shadows at high quality."}}
MATERIAL = {"roughness": integer(-1, 10), "metallic": integer(-1, 10)}
OPS = {
    "add": obj({"op": choice("add"), **ANYWHERE, **FREELY, **LABELS}, "op", "x", "z", "height", "yaw"),
    "edit": obj({"op": choice("edit"), "id": IDENTIFIER, **ANYWHERE, **FREELY, **LABELS}, "op", "id"),
    "transform": obj({
        "op": choice("transform"),
        "ids": {"type": "array", "minItems": 1, "maxItems": 128, "uniqueItems": True,
                "items": IDENTIFIER, "description": "Query IDs. First is pivot."},
        "turns": {**integer(-3, 3), "description": "Pivot turns. +1 maps (x,z) to (z,-x)."},
        "dx": number(-8192, 8192), "dz": number(-8192, 8192),
    }, "op", "ids"),
    "copy": obj({
        "op": choice("copy"),
        "ids": {"type": "array", "minItems": 1, "maxItems": 128, "uniqueItems": True,
                "items": IDENTIFIER, "description": "Copies remap internal links and omit rules."},
        "dx": number(-8192, 8192), "dz": number(-8192, 8192),
    }, "op", "ids"),
    "remove": obj({"op": choice("remove"), "id": IDENTIFIER}, "op", "id"),
    "clear": obj({"op": choice("clear"), "x": number(-4096, 4096), "z": number(-4096, 4096), "radius": number(0.5, 1000), "slot": integer(0, 511),
                  "group": {k: v for k, v in LABELS["group"].items() if k != "description"}}, "op", "x", "z", "radius"),
    "land": obj({"op": {**choice("land"), "description": "Shape the ground of a large world, see WORLD.md"},
                 "do": {**choice("raise", "lower", "level", "smooth", "slope", "carve", "noise", "picture", "clear"),
                        "description": "slope and carve use points and width, the others x, z, radius"},
                 "x": number(-4096, 4096), "z": number(-4096, 4096), "radius": number(2, 1500),
                 "height": {**number(-250, 250), "description": "m. By (raise, lower, noise) or to (level, picture white)"},
                 "falloff": {**number(0, 1), "description": "Share of radius or half width that slopes"},
                 "points": {"type": "array", "minItems": 2, "maxItems": 64, "description": "[x,z] or [x,z,height]. A bed only falls",
                            "items": {"type": "array", "minItems": 2, "maxItems": 3, "items": number(-4096, 4096)}},
                 "width": number(2, 200), "depth": number(0.1, 50), "seed": integer(0, 2147483647),
                 "size": {**number(4, 1000), "description": "m. Widest hills or reach of smooth"},
                 "file": pattern(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}\.png"), "low": number(-50, 200)}, "op", "do"),
    "settle": obj({"op": {**choice("settle"), "description": "Sink scenery of a large world into sloping land"},
                   "x": number(-4096, 4096), "z": number(-4096, 4096), "radius": number(0.5, 1500), "slot": integer(0, 511),
                   "group": {k: v for k, v in LABELS["group"].items() if k != "description"}}, "op", "x", "z", "radius"),
    "paint": obj({"op": {**choice("paint"), "description": "Draw on the ground of a large world. grass takes paths and forest floor away"},
                  "kind": choice("path", "forest", "grass"),
                  "points": {**array(array(number(-4096, 4096), 2, 2), 1, 64), "description": "x, z in m of a curve. One is a round spot"},
                  "width": number(1, 400)}, "op", "kind", "points", "width"),
    # Regions.plant checks names and shapes, so the published list stays short. MCP.md explains the fields.
    "meadow": obj({"op": choice("meadow"), "name": {"type": "string"}, "slots": array(integer(0, 511), 1, 8),
                   "density": {**number(.01, 4), "description": "Per m²"}, "height": array(number(.02, 10), 2, 2),
                   "reach": integer(10, 120), "seed": integer(0, 999999), "clump": integer(0, 100),
                   "keep_off": array(choice("road", "water", "woods"), 0, 3), "wind": BOOL,
                   "area": {**array(integer(-4096, 4096), 0, 3), "description": "x, z, radius in m"},
                   "clear": {**array(array(integer(-4096, 4096), 3, 4), 0, 16), "description": "Circles x, z, radius or boxes x, z, half width, half length"}}, "op", "name"),
    "meadow_remove": obj({"op": choice("meadow_remove"), "name": {"type": "string"}}, "op", "name"),
    "light": obj({"op": choice("light"), **LIGHT}, "op"),
    "material": obj({"op": choice("material"), "slot": SLOT, **MATERIAL}, "op", "slot"),
}
PROJECT = {"project": pattern(NAME)}
WRITE = {**PROJECT, "revision": pattern("[a-f0-9]{64}")}
CAMERA = {"shot": choice("hero", "wide", "plan", "vista", "play"), "focus_id": IDENTIFIER,
          "weather": integer(0, 100), "safe_fx": BOOL}
PATCH = {**WRITE, **CAMERA, "dry_run": BOOL, "include_image": BOOL}
LEVEL = {"level": integer(1, 12)}
ONE_OR_ALL = {"level": {**integer(1, 12), "description": "Leave out for the whole game"}}
WORLD_SEEDS = {"grid": 0, "aster": 42, "rime": 731, "ember": 1804}
# "game" is the short one to build on. The others are finished: tools/starter_games.py. "valley" and "wide" have a large world.
GAME_TEMPLATES = ("game", "valley", "escape", "arena", "climb", "runner", "wide")
CREATE = {"template": choice("blank", *GAME_TEMPLATES, "harbor", "circuit", "salvage", "tempest", "vale", "relay", "keeper"), "world": choice(*WORLD_SEEDS),
          "look": choice("classic", "cinematic")}
ASSET = choice("project_file", "project_glb", "project_gltf", "lighthouse", "lookout", "rowboat", "forge_station", "forge_lookout",
               "forge_beacon", "forge_cottage", "forge_chandlery", "forge_boathouse", "forge_lamp")
CLIP_NAME = pattern("[ -~]{0,80}")
NAMED = {"type": "string", "maxLength": 200}   # tools/intake_tools.py checks it.
IMPORT_FIELDS = {   # HOW in tools/intake_tools.py has the fields of `how`.
    "replace_model": {**NAMED, "description": "Name instead of slot"},
    "how": {"type": "object", "additionalProperties": True, "description": "Of project_file: material, normal=directx, repeat, up, inside, use=title/text/music, models+tile+x+z (maps). MCP.md"},
}
PLACEMENTS = 128
OPERATIONS = {"type": "array", "minItems": 1, "maxItems": 512, "items": {"oneOf": list(OPS.values())},
              "description": "In order. Transform turns, then moves by dx/dz m."}
TEMPEST = ("keeper", "coil", "glass", "bench", "beacon")
PLAYABLE = ("circuit", "salvage", "tempest")
# connect adds the roles of games.
SCENE_ROLES = ("scenery", "gate", "depot", "pod", *TEMPEST)
ROLES = choice(*SCENE_ROLES)
TEAM_LABEL = {"author": pattern("[A-Za-z0-9][ A-Za-z0-9_./-]{0,39}"),
              "task": pattern("[!-~][ -~]{0,89}")}
TEAM_TOOLS = {
    "project_propose": ("Queue a rendered proposal at this revision. Returns token without saving.",
                        obj({**LEVEL, **WRITE, **TEAM_LABEL, **CAMERA, "operations": OPERATIONS, "include_image": BOOL},
                            "project", "revision", "author", "task", "operations")),
    "project_proposals": ("List pending proposals and recent decisions.",
                          obj(PROJECT, "project")),
    "project_review": ("Rebase a proposal for review. Returns field changes and preview. difference adds before/after and "
                       "heatmap.",
                       obj({**WRITE, "token": WRITE["revision"], "difference": BOOL, "include_image": BOOL},
                           "project", "token")),
}
DECIDE = ("Trusted lead only. To approve, call project_review with difference=true and include_image=true "
          "on this connection. Inspect the changes and image, then use the exact project, token and revision. "
          "Saves a recovery snapshot. To reject a conflict, use a token from project_proposals and its current "
          "revision. Each attempt consumes the last review and queue listing.",
          obj({**WRITE, "token": WRITE["revision"], "decision": choice("approve", "reject")},
              "project", "revision", "token", "decision"))
WEB_REPLAY = obj({
    "steps": {"type":"array", "minItems":1, "maxItems":512,
              "items":obj({"ticks":integer(1,7200), "x":integer(-100,100), "z":integer(-100,100),
                           "dash":BOOL, "action":BOOL}, "ticks")},
    "status":choice("playing","won","lost"),
    "min_score":integer(0,2147483647),
}, "steps")

# Agents without this checkout never see MCP.md. This is what they need before the first call.
SAVING = ("Every game saves by itself, at each checkpoint and when the player leaves, and its title then offers Continue. It "
          "also keeps the best score.")
# From play/harm.blood. An agent built two extra projects to find this out.
LOSING = ("At 0 health the player loses a life and, while one is left, returns to the last checkpoint with full health. Without "
          "one the game is lost, so with lives 1 at once. A fall costs 1 health and also leads back to the checkpoint. A hazard "
          "takes its value in health. What was collected, opened or defeated stays so.")
LOOP = """Parallax makes 3D games for desktop and browsers. These tools do everything, without a compiler or editor.
Loop: %s
Every change needs the revision you last saw and returns a new one with what changed. project_inspect shows everything. If it is stale, inspect again.
Omitted fields keep their value.
Units: metres, degrees for yaw, and what each gameplay field states. +X is right, -Z is north, away from the camera. Models face +Z.
Keys, for the texts of a game: WASD or arrows move. Space jumps, or dashes in a game without a jump, or attacks in a game with neither. \
Shift dashes. E or a click attacks. Esc pauses, R restarts, M mutes. A gamepad and touch buttons also work. Name only what the settings turn on.
""" + SAVING + "\n" + LOSING + """
Look at the pictures and read the playtest before you call a game finished. An expert run should win, an idle run should not."""
AUTHOR_LOOP = LOOP % """project_create template=game gives a small working game. project_model and project_character make models without files. \
project_patch places them and sets components, rules, texts and settings in one batch, where id -1 is the first placement you add. \
It also adds water, loose bodies, joints and crowds: ask project_inspect with operation=water. \
project_check finds what is broken, project_playtest plays it in five styles, project_replay shows frames of a run. \
project_export writes the desktop player, or target=browser a web page, and proves that it replays a recorded run. project_revert undoes any change. \
GLB, picture and sound files go in the project's imports folder."""
WORKER_LOOP = LOOP % """project_list and project_inspect show the work. Try operations privately with project_check, project_playtest and \
project_replay, then send them with project_propose for review. This connection cannot save, add models or export."""
WEB_PREVIEW = (
    "Offline Chrome PNG and state with edits. Up to 360 frames at 60 Hz. "
    "Press, hold, release per step. Enter starts, arrows and Space play. No steps for menu.",
    obj({**WRITE, "operations": OPERATIONS, "backend": choice("webgl2", "webgpu", "auto"),
         "focus_id": {**IDENTIFIER, "description": "Gallery ID to frame before input."},
         "viewport": choice("desktop", "compact", "phone"),
         "steps": {"type": "array", "minItems": 1, "maxItems": 32,
                   "items": obj({"frames": integer(1, 360),
                                 "keys": {"type": "array", "minItems": 1, "maxItems": 4,
                                          "uniqueItems": True,
                                          "items": choice("Enter", "Escape", "Space", "ArrowUp", "ArrowDown",
                                                          "ArrowLeft", "ArrowRight", "e", "g", "t", "f", "r",
                                                          "h", "m", "p", "F3")}}, "frames")}},
        "project", "revision"))

WEB_SETTINGS = obj({
    "mode": choice("gallery", "runner", "vale", "guest"),
    "stage": choice("court","scene"),
    "camera": obj({"x": integer(-1850,1850), "z": integer(-1850,1850),
                   "height": integer(2,180), "distance": integer(0,180),
                   "follow": IDENTIFIER}, "height","distance"),
    "character": obj({"id": IDENTIFIER, "sha256": WRITE["revision"],
                      "clips": obj({k:pattern("[ -~]{1,80}") for k in ("idle","move","dash","hurt","cheer")}, "idle")},
                     "id","sha256","clips"),
    "module": {**WRITE["revision"], "description": "SHA-256 of a host-approved Blood guest module."},
    "models": {"type": "array", "minItems": 1, "maxItems": 8,
               "items": obj({"kind": {**integer(0,255), "description":"0 for decorative scenery, 1-255 for game objects"}, "slot": SLOT, "glow": integer(0,100)}, "kind","slot")},
    "goal": pattern("[!-~][ -~]{0,29}"),
    "dash": pattern("[A-Za-z]{1,9}"),
    "hint": pattern("[!-~][ -~]{0,57}"),
    "instructions": pattern("[!-~][ -~]{0,199}"),
    "format": choice("html", "folder"),
    "backend": choice("webgl2", "webgpu", "auto"),
    "actors": {"type": "array", "minItems": 1, "maxItems": 128,
               "items": obj({"id": IDENTIFIER, "kind": choice("player","firefly","shrine","rock","wisp")},
                            "id", "kind")},
    "title": {**pattern(r"[A-Za-z0-9]{1,8} [A-Za-z0-9]{1,8}"),
              "description": "Two-word runner or guest menu and tab title."},
    "music": {**WRITE["revision"], "description": "SHA-256 of browser.mp3 in this project."},
    "companion": {**SLOT, "description": "Runner menu companion GLB slot."},
    "markers": {"type": "array", "minItems": 1, "maxItems": 128,
                "items": obj({"id": IDENTIFIER, "kind": choice("train", "barrier", "gate", "coin", "magnet", "shield", "double"),
                              "guide": BOOL}, "id", "kind", "guide")},
    "tints": {"type": "array", "minItems": 1, "maxItems": 128,
              "items": obj({"id": IDENTIFIER, "color": pattern("#[0-9a-fA-F]{6}")}, "id", "color")},
})
PLAN = obj({"steps": array(obj({"ticks": {**integer(1, 72000), "description": "Held for this many ticks, 120 per second"},
                                "x": {**integer(-100, 100), "description": "World axis. 100 is full speed to the right, +X"},
                                "z": {**integer(-100, 100), "description": "World axis. -100 is full speed north, -Z"},
                                "dash": BOOL, "action": BOOL, "jump": BOOL,
                                "turn": integer(0,4095), "tilt": integer(-1024,1023),
                                "pick": {**integer(1, 31), "description": "Request inspect.offers[].pick once on press"}}, "ticks"), 1, 20000),
            "status": choice("playing", "won", "lost"), "min_score": integer(0, 2147483647)})
LEVEL_INPUT = obj({"steps": {**PLAN["properties"]["steps"], "minItems": 0}}, "steps")
PLAN["properties"]["levels"] = array(LEVEL_INPUT, 1, 12)
# The guest adapter still accepts only WEB_REPLAY. Ordinary games may
# also submit a route across cards, with the same per-level input bounds.
EXPORT_STEPS = {**PLAN["properties"]["steps"], "maxItems": 512,
                "items": obj({**PLAN["properties"]["steps"]["items"]["properties"],
                              "ticks": integer(1, 7200)}, "ticks")}
EXPORT_REPLAY = obj({**WEB_REPLAY["properties"], "steps": EXPORT_STEPS,
                     "levels": array(obj({"steps": {**EXPORT_STEPS, "minItems": 0}}, "steps"), 1, 12)})
SEED = integer(0, 2147483647)
WEATHER_FIELDS = {"start": integer(0, 1000000), "duration": integer(1, 120000), "light": integer(0, 3),
                  "rain": integer(0, 100), "fog": integer(0, 100), "dark": integer(0, 100), "cover": integer(0, 10)}
CLOSE_UP = {**obj({"id": IDENTIFIER, "part": choice("body", "face", "hands", "feet"), "turn": integer(-180, 180), "lift": integer(-80, 80),
                   "distance_cm": integer(5, 5000)}, "id"),
            "description": "From close by. Follows the part. turn 0 is its front"}
WEATHER_TRANSITION = obj(WEATHER_FIELDS, *WEATHER_FIELDS)
HISTORY_INPUT = obj({k: PLAN["properties"][k] for k in ("steps", "levels")})
COMPARE_INPUT = obj({"steps": PLAN["properties"]["steps"]}, "steps")
AUDIO = obj({"from": integer(0, 72000), "ticks": integer(1, 360), "cue": choice(*sounds.CUES, "spark", "message", "clock")})
INSPECT = obj({"from": integer(0, 72000), "count": integer(1, 8), "compare": COMPARE_INPUT, "resume_at": integer(1, 72000), "card_after": integer(1, 11)})
# Blood owns and validates the versioned pin and transfer plans, including
# disjoint chains, reachable joints, clip times and the authored node IDs.
PIN = {"type": "object", "additionalProperties": True,
       "description": "{schema:1,clip,contacts:[{chain:[root,mid,tip],target:[x,y,z],pole:[x,y,z],start,end,blend?,follow?,grip?,bend_deg?,swing_m?}]}. "
                      "1–16 holds on ≤4 disjoint chains. Separate holds/ramps. Metres Y up, ticks 0–1200 (120 Hz), blend 0–120. follow carries target. grip [x,y,z] pins tip-local point + orientation to follow. bend_deg [min,max] 0–180. swing_m (0,10] above higher endpoint to next same-chain hold requires matching bends, no follow or blend, ≥4 ticks free."}
TRANSFER = {"type": "object", "additionalProperties": True,
            "description": "{source_slot,schema:1,clip,state,name,pairs:[{source,target,translation_scale?}]}. "
                           "1–128 reviewed pairs. Scale 0.01–100 for translation, omit for rotations only."}
LAYER = {"type": "object", "additionalProperties": True,
         "description": "{schema:1,base,clip,name,state,nodes,protect?,start?,end?,blend?,mode?,weight?}. "
                        "Two clip IDs. 1–32 rotation nodes. add or replace at 120 Hz. Inspect rig.channels first."}
CHARACTER = {"type": "object", "additionalProperties": True, "description": "See tools/character.py"}
STATES = ("idle", "move", "dash", "hurt", "cheer", "attack", "jump", "die", "run")
STYLE = choice("expert", "careful", "reckless", "idle")  # connect takes the list from bin/play.
PLAYTEST = ".mcp-playtest.json"
PLAYTESTED = obj({"revision": WRITE["revision"], "winnable": BOOL, "asks_nothing": BOOL, "wins": {
    "type": "object", "additionalProperties": True}, "seconds": number(0, 600)}, "revision", "winnable", "asks_nothing", "wins")
MODELS = array(obj({"name": model_kit.MODEL_NAME, "slot": MODEL_SLOT, "parts": model_kit.PART_LIST}, "name", "parts"), 1, 8)
TOOLS = {
    **TEAM_TOOLS,
    "project_query": (
        "Filter placements by radius (m) at x,z or near_id. Groups include descendants.",
                      obj({**LEVEL, **WRITE, "role": ROLES,
                           "model": pattern("[A-Za-z0-9_./ -]{1,100}"), "slot": SLOT,
                           "name": pattern("[A-Za-z0-9_ -]{1,24}"), "group": LABELS["group"],
                           "x": ANYWHERE["x"], "z": ANYWHERE["z"], "near_id": IDENTIFIER,
                           "radius": integer(0, 5500), "limit": integer(1, 128)}, "project")),
    "project_profile": (
        "Frame percentiles, hitches, GPU times. Default 270 game frames. Other scenes warm up for 24.",
                        obj({**LEVEL, **WRITE, **CAMERA, "operations": OPERATIONS, "frames": integer(30, 600),
                             "size": choice("800x450", "1280x720", "1600x900", "1920x1080"),
                             "quality": choice("low", "balanced", "high"), "budget_ms": integer(1, 100)},
                            "project", "revision")),
    "project_list": ("Page with after. include_access reports library and destination IDs, role and session.",
                     obj({"after": pattern(NAME), "include_access": BOOL})),
    "project_create": (
        "Try game, valley, escape, arena, climb or runner on desktop and web. Blank has five shapes. Island defaults to Aster, "
        "tempest Rime. Web also has vale, relay, keeper.",
                       obj({**PROJECT, **CREATE, "mass": integer(1, 5), "include_image": BOOL}, "project")),
    "project_inspect": ("Revision, IDs, slots, groups, settings, agent_review. operation=list, models or component.speed.",
                        obj({**LEVEL, **PROJECT, "operation": pattern(r"[a-z_]{1,32}(?:\.[a-z_0-9]{1,48})?")}, "project")),
    "project_sites": ("9x9 grid in metres. Prefer dry, flat centres.",
                      obj({**WRITE, "x": LOCATION["x"], "z": LOCATION["z"], "step": integer(1, 100)},
                          "project", "x", "z", "step")),
    "project_audit_site": (
        "Is a footprint and its +Z approach (8x2 m), or a way, steep, flooded or blocked? next_id for "
        "addition.",
                           obj({**LEVEL, **WRITE, "id": IDENTIFIER, "length": integer(1, 48),
                                "width": integer(1, 20), "near": {**integer(1, 200), "description": "Free places within m"},
                                "through": {**array(array(number(-4096, 4096), 2, 2), 2, 24), "description": "[x,z] of a way"},
                                "operations": OPERATIONS}, "project")),
    "project_patch": (
        "Atomic. dry_run previews. request_id for exact retries. [before,after], added_ids, revision. Metres, "
        "yaw degrees, materials tenths (-1 inherit). 128 placements, 24 models. Games need large_world for fractional or >1850 m scenery.",
        obj({**LEVEL, **PATCH, "operations": OPERATIONS, "request_id": pattern(r"[A-Za-z0-9_-]{8,64}"),
             "large_world": BOOL}, "project", "revision", "operations")),
    "project_baseline": ("Save scene + render for compare/merge. Default vista.",
                         obj({**LEVEL, **WRITE, **CAMERA, "include_image": BOOL}, "project", "revision")),
    "project_compare": ("Diff baseline vs saved or proposed scene by ID and RGB. Optional difference strip.",
                        obj({**LEVEL, **WRITE, "baseline": pattern(BASELINE), "operations": OPERATIONS,
                             "tolerance": integer(0, 255), "max_changed_pixels": integer(0, 360000),
                             "include_image": BOOL}, "project", "baseline")),
    "project_merge": ("Rebase baseline edits atomically. Conflicts abort. Preview with dry_run.",
                      obj({**LEVEL, **PATCH, "baseline": pattern(BASELINE), "operations": OPERATIONS},
                          "project", "baseline", "revision", "operations")),
    "project_diagnose": ("Private layout and native render checks.",
                         obj({**LEVEL, **WRITE, "operations": OPERATIONS}, "project")),
    "project_preview": (
        "Opening PNG. shot=plan overhead. Later via project_replay.",
                        obj({**LEVEL, **WRITE, **CAMERA}, "project")),
    "project_playtest": (
        "Try project_replay with pilot and seed. Circuit/Salvage/Tempest give one run and PNG.",
                         obj({**ONE_OR_ALL, **WRITE, "operations": OPERATIONS, "styles": array(STYLE, 1, 8, uniqueItems=True),
                              "seeds": {**integer(1, 8), "description": "Runs per style. Default 2"},
                              "seed": {**SEED, "description": "First seed. Default 1"},
                              "seconds": {**integer(5, 600), "description": "Seconds per run. Default 180"}}, "project")),
    "project_show": (
        "Grid recording. Steps + tick, or levels without tick. Streams use Compare play. Replace agent_review.token.",
        obj({**WRITE, "plan": HISTORY_INPUT, "seed": SEED, "tick": integer(0, 72000),
             "digest": pattern("[a-f0-9]{16}"), "replace": WRITE["revision"]}, "project", "revision", "plan")),
    "project_replay": (
        "Plan (W+A x=-71,z=-71) or pilot. 120 Hz moments title/end/2-240/1-card. host=both compares. "
        "motion 2 ticks/frame to tick. WebGPU gpu_effects needs motion, gpu_contacts adds grid walls, gpu_cull needs streams, gpu_light=false drops bounce, glow, lamp shadows. visibility=0 or ID. Browser pick=[x,y,ID?] top-left px, 1–4 moments. Returns solid hit and panel bounds. shadow_lamp=cone ID, weather_transition in ticks, reduced_motion shows the calm view. "
        "Inspect inputs/goals/hits/gates/loss/cues. Streams need plan. compare finds first changed field (browser checks 4096 ticks), resume_at save. levels use inspect.card_after=N. audio: native WAV of the final mix + level per part (0,120 ticks).",
                       obj({**LEVEL, **WRITE, "operations": OPERATIONS, "plan": PLAN, "pilot": STYLE, "seed": SEED, "stick": BOOL, "inspect": INSPECT, "audio": AUDIO,
                            "gpu_effects": BOOL, "gpu_contacts": BOOL, "gpu_cull": BOOL, "gpu_light": BOOL, "shadow_lamp": IDENTIFIER, "weather_transition": WEATHER_TRANSITION, "close_up": CLOSE_UP, "reduced_motion": BOOL, "visibility": integer(0, 2147483646), "pick": array(integer(0, 2147483646), 2, 3), "sun": choice("high", "medium", "low"), "motion": integer(1, 240), "moments": array(pattern("(?:title|end|(?:[0-9]{1,2}-)?[0-9]{1,5}|[0-9]{1,2}-card)"), 1, 12,
                                             description="Default title, 3 ticks, end"),
                            "host": choice("native", "browser", "both"), "native_player": choice("blood", "c"), "backend": choice("webgl2", "webgpu"), "viewport": choice("desktop", "phone"),
                            "size": {**pattern(r"[0-9]{3,4}x[0-9]{3,4}"), "description": "Even 800x450 to 2560x1440. Browser alone from 640x360. With audio set include_image=true."}, "quality": choice("low", "balanced", "high"),
                            "seconds": integer(5, 600), "include_plan": {**BOOL, "description": "Return editable steps"},
                            "include_image": BOOL}, "project")),
    "project_add_asset": ("project_file opens any file of imports/: GLB, FBX, DAE, OBJ, 3MF, VRM, BVH, BLEND, ZIP, textures, fonts, sounds, Tiled, LDtk, CSV, PO. Append, or replace by slot or name. "
                          "project_glb and _gltf need sha256. Pin source_hash from dry_run.",
                          obj({**WRITE, **LEVEL, "asset": ASSET, "file": NAMED, **IMPORT_FIELDS,
                               "slot": MODEL_SLOT, "source_hash": WRITE["revision"], "sha256": WRITE["revision"], "seed": integer(0, 2147483647),
                               "stories": integer(1, 5), "bays": integer(1, 4), "dry_run": BOOL},
                              "project", "revision", "asset")),
    "project_model": (
        "Bind shapes to new or existing slots. Metres, +Y up, +Z forward, base "
        "grounded. Returns size and scale.",
        obj({**WRITE, "models": MODELS, "dry_run": BOOL}, "project", "revision", "models")),
    "project_model_preview": (
        "Inspect parts or clips. One slot with rig:{} samples rest. rig.clip and tick "
        "for pose, rig.source_slot for retarget pairs. IDs are revision-specific.",
        # The same list as project_model, so that an agent can try it and then save it unchanged.
        obj({**WRITE, "models": MODELS, "slots": array(MODEL_SLOT, 1, 8, uniqueItems=True), "yaw": LOCATION["yaw"],
             "rig": obj({"clip": integer(0, 65535), "tick": integer(0, 72000), "source_slot": MODEL_SLOT,
                         "channel_offset": integer(0, 3072),
                         "node": {**integer(0, 65535), "description": "Include this node’s world matrix"}})}, "project")),
    "project_character": (
        "Rig with idle, move, dash, hurt, cheer, attack, jump, die and run clips. "
        "dry_run describes, include_image previews. Slots 0-23 can act.",
        obj({**WRITE, "slot": MODEL_SLOT, "character": CHARACTER, "dry_run": BOOL, "include_image": BOOL},
            "project", "revision", "character")),
    "project_animation": (
        "Bind or import clips, bake pin/layer/retarget to new GLB in slot. "
        "Inspect via project_model_preview rig. Preview via dry_run and pose_tick.",
        obj({**WRITE, "slot": MODEL_SLOT, "pin": PIN, "retarget": TRANSFER, "layer": LAYER, "pose_tick": integer(0, 1200),
             "file": NAMED, "sha256": WRITE["revision"], "clips": {**obj({s: CLIP_NAME for s in STATES}),
                                             "description": "State to clip name. Empty matches by name again"},
             "own_motion": array(choice(*STATES), 1, len(STATES), uniqueItems=True,
                                 description="States that use the engine's own motion instead of a clip"),
             "stride": {**number(0, 10000), "description": "Metres that one loop of the move clip covers in the file"},
             "yaw": {**number(-360, 360), "description": "Degrees to turn a model that does not face +Z"},
             "dry_run": BOOL}, "project", "revision", "slot")),
    "project_model_remove": (
        "Remove an unused model. Last slot and placements fill the gap. Returns moved and "
        "undo snapshots.",
        obj({**WRITE, "slot": MODEL_SLOT, "dry_run": BOOL}, "project", "revision", "slot")),
    "project_generate": (
        "List offline generators. Text or a single object on plain/clear imports/ image starts a model. "
        "Poll by job. Preview with revision, dry_run and include_image. Hidden sides inferred.",
        obj({**WRITE, "picture": pattern(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.(?:png|jpe?g|webp)"), "text": pattern("[ -~]{1,500}"),
             "generator": pattern("[a-z0-9][a-z0-9_-]{0,31}"), "faces": integer(500, 80000), "job": pattern("job-[0-9a-f]{8}"),
             "cancel": BOOL, "name": {**pattern("[A-Za-z0-9][A-Za-z0-9 _-]{0,39}"), "description": "For the new model file"},
             "slot": {**MODEL_SLOT, "description": "Replace slot or omit to append"},
             "tilt": {**integer(-90, 90), "description": "Lean back in degrees"},
             "yaw": {**integer(-180, 180), "description": "Degrees toward +Z"},
             "dry_run": BOOL, "include_image": BOOL}, "project")),
    "project_make_game": ("Enable grid gameplay, rules and text.",
                          obj({**WRITE, "dry_run": BOOL}, "project", "revision")),
    "project_prefab": (
        "Link objects on grid levels. create from level, ids (pivot first), saved rules and copies. place more, update from source or operations, reset key, release key or group. Inspect prefabs first.",
        obj({**WRITE, "name": pattern("[A-Za-z][A-Za-z0-9_-]{0,23}"),
             "action": choice("create", "place", "update", "reset", "release"),
             "level": integer(1, 12), "ids": array(integer(1, 2147483646), 1, 32),
             "rules": array(integer(1, 2147483646), 0, 16), "key": integer(1, 2147483646),
             "copies": array(obj({"level": integer(1, 12), "x": integer(-1850, 1850),
                                 "z": integer(-1850, 1850)}, "level", "x", "z"), 1, 128),
             "operations": OPERATIONS, "dry_run": BOOL, "request_id": pattern(r"[A-Za-z0-9_-]{8,64}")},
            "project", "revision", "name", "action")),
    "project_level": (
        "Add from level (default 1) with layout player or starter (Studio goal), or restore scene. Copy keeps all. Remove keeps file.",
        obj({**WRITE, "action": choice("add", "copy", "rename", "move", "remove"), "level": integer(1, 12),
             "layout": choice("player", "starter"), "request_id": pattern(r"[A-Za-z0-9_-]{8,64}"),
             "name": pattern("[!-~][ -~]{0,39}"),
             "to": {**integer(1, 12), "description": "Default last"},
             "scene": pattern(r"[A-Za-z0-9][A-Za-z0-9_./-]{0,200}\.pxs"),
             "dry_run": BOOL}, "project", "revision", "action")),
    "project_sound": (
        "make uses preset with pitch %/ms/seed (100/360/1). add takes imports/ WAV or MP3/OGG via ffmpeg. "
        "Both measure, id replaces. project_listen auditions. cues id 0 mutes, omit id to reset.",
        obj({**WRITE, "action": choice("add", "make", "change", "remove", "cues"),
             "sounds": array(obj({"id": integer(1, sounds.MOST), "file": pattern(sounds.IMPORT), "sha256": pattern("[0-9a-f]{64}"),
                                  "preset": choice(*sounds.EFFECTS), "pitch": integer(60, 160),
                                  "ms": integer(60, 1600), "seed": integer(1, 65535),
                                  "kind": {**choice(*sounds.SECONDS), "description": "At most 30, 120 and 600 s"},
                                  "name": pattern("[!-~][ -~]{0,39}"),
                                  "volume": {**integer(0, 100), "description": "Default suits the built-in sounds"},
                                  "near": integer(0, 399), "far": {**integer(1, 400), "description": "Placed sounds: metres of full volume and of silence (4/40)"}}), 1, 16),
             "cues": array(obj({"cue": choice(*sounds.CUES), "id": integer(0, sounds.MOST)}, "cue"), 1, len(sounds.CUES)),
             "dry_run": BOOL}, "project", "revision", "action")),
    "project_listen": (
        "WAV and levels by id. Default first 2 s with player gain. source bypasses gain.",
        obj({**WRITE, "id": integer(1, sounds.MOST), "start_ms": integer(0, 599999),
             "duration_ms": integer(1, sounds.LISTEN_MS), "mode": choice("player", "source")}, "project", "revision", "id")),
    "project_code": (
        "Blood game/. See GAMECODE.md. Write compiles, absent text deletes. Check compiles. Build tests then enables replay/export. "
        "Ask before building others' code. No file/network/process access.",
        obj({**PROJECT, "action": choice("read", "write", "check", "build", "restore"),
             "code": {**WRITE["revision"], "description": "Current code hash if any"},
             "files": array(obj({"name": pattern(r"[a-z][a-z0-9_]{0,63}\.blood"), "text": {"type": "string", "maxLength": 262144}}, "name"), 1, 16),
             "names": array(pattern(r"[a-z][a-z0-9_]{0,63}\.blood"), 1, 64),
             "token": {**pattern(r"[0-9]{19}-[0-9a-f]{12}\.code"), "description": "before of a write"}}, "project", "action")),
    "project_check": (
        "Check player, links, goals, loss, text. IDs + fixes. Warnings allow "
        "export.",
                      obj({**ONE_OR_ALL, **WRITE, "operations": OPERATIONS}, "project")),
    "project_history": ("List 64 snapshots (level selects marked scenes only) or baselines. Compare 12 rows by id. Plan for .pxs grid/streams or receipted .pxw (32 squares). .json bindings.",
                        obj({**WRITE, **LEVEL, "baselines": BOOL, "before": pattern(f"(?:{SNAPSHOT}|{BASELINE})"),
                             "snapshot": pattern(SNAPSHOT), "offset": integer(0, 4096), "id": IDENTIFIER, "plan": HISTORY_INPUT, "seed": SEED},
                            "project")),
    "project_revert": ("Restore scene or assets safely.",
                       obj({**LEVEL, **PATCH, "snapshot": pattern(SNAPSHOT)}, "project", "revision", "snapshot")),
    "project_web": (
        "Set checked web defaults. Vale one role/ID. Runner Track/<section> markers and Props/<section> scenery at same Z. "
        "Guest needs approved digest, optional kind→slot (0 scenery), character ID + clips + imports/<sha256>.glb. "
        "Tints #RRGGBB. Verify guest steps/status.",
                    obj({**WRITE, "web": WEB_SETTINGS, "replay": WEB_REPLAY, "dry_run": BOOL}, "project", "revision", "web")),
    "project_export": (
        "Native c or grid blood. HTML or HTTP folder (streams). Replay steps/levels at seed 1 vs status/min_score. Guest needs steps. WebGPU falls back to WebGL 2. Browser models over model_mb (48) get smaller pictures.",
                       obj({**WRITE, "target": choice("native", "browser"), "host": choice("c", "blood"), "backend": choice("webgl2", "webgpu"), "gpu_effects": BOOL, "gpu_contacts": BOOL, "gpu_cull": BOOL, "gpu_light": BOOL, "shadow_lamp": IDENTIFIER, "weather_transition": WEATHER_TRANSITION, "web": WEB_SETTINGS, "replay": EXPORT_REPLAY,
                            "format": choice("html","folder"), "model_mb": {"type": "integer", "minimum": 1, "maximum": 48}},
                           "project", "revision")),
}
# Without a number these refuse a game with several levels, as everything with operations does.
LEVEL_FIRST = {"project_baseline", "project_compare", "project_merge", "project_audit_site", "project_profile"}
LEVEL_ALONE = {"project_playtest", "project_replay"}
ALONE = "This level was played by itself, with its own settings. What earlier levels leave the player shows only in the whole game."
MODEL_TOOLS = {"project_add_asset", "project_model", "project_character", "project_animation", "project_generate"}
READ_ONLY = {"project_model_preview", "project_replay", "project_check", "project_query", "project_profile", "project_review", "project_proposals", "project_list", "project_inspect", "project_history", "project_preview",
             "project_sites", "project_audit_site", "project_playtest", "project_compare", "project_diagnose", "project_listen"}
# SCENE_LIMIT holds for v1 to v5. A v6 scene also carries the game.
MANIFEST_LIMIT, SCENE_LIMIT, GAME_LIMIT, MODEL_LIMIT = 65536, 16384, 65536, 128 << 20
EXT = ".exe" if os.name == "nt" else ""


def connect(sdk):
    """Publish the gameplay operations once the SDK's runtime has described its own fields.

    Without bin/play the scene, island and browser starter tools keep working.
    """
    old = game_scene.kinds()
    reason = game_scene.connect(sdk / "bin" / ("play" + EXT))
    for kind in old:
        OPS.pop(kind, None)
    if reason is None:
        OPS.update(game_scene.tables().operations())
        STYLE["enum"][:] = game_scene.tables().styles
    OPERATIONS["items"]["oneOf"][:] = OPS.values()
    roles = next(c.names for c in game_scene.tables().components if c.name == "role") if reason is None else []
    ROLES["enum"][:] = [*SCENE_ROLES, *(r for r in roles if r not in SCENE_ROLES)]
    return reason


# Long records that several tools accept, and the tools that may publish them in full.
SHARED = ((WEATHER_TRANSITION, ("project_replay", "project_export")), (OPERATIONS, ("project_patch", "project_propose")), (WEB_SETTINGS, ("project_web", "project_export")), (WEB_REPLAY, ("project_web", "project_export")),
          (model_kit.PART_LIST, ("project_model", "project_model_preview")))


def listed(character):
    """The descriptions already name every feature and accessory, each with the kind or place it fits."""
    parts = dict(character["properties"])
    for name, key in (("features", "properties"), ("accessories", "items")):
        if name in parts:
            whole = parts[name][key]
            parts[name] = {**parts[name], key: {k: {"type": "string"} for k in whole} if key == "properties" else {"type": "string"}}
    return {**character, "properties": parts}


def in_words(name, rule):
    """One field of a system in a few words: name, what it takes, and what it is for. None for what needs its schema."""
    kind, about = rule.get("type"), rule.get("description", "")
    if "enum" in rule:
        takes = "|".join(map(str, rule["enum"]))
    elif kind in ("integer", "number") and "minimum" in rule and "maximum" in rule:
        # Every ID has the same range, and says so by its name.
        takes = "ID" if rule["maximum"] == IDENTIFIER["maximum"] else f"{rule['minimum']}..{rule['maximum']}"
    elif kind == "boolean":
        takes = "true|false"
    elif kind == "array" and (item := in_words("", rule["items"])):
        takes = f"[{item}] x{rule.get('minItems', 0)}..{rule.get('maxItems', '')}"
    elif kind == "string":
        takes = "#rrggbb" if "#[0-9a-fA-F]{6}" in rule.get("pattern", "") else "text"
    else:
        return None
    about = "" if about.startswith("ID. -1") else about.removeprefix("In ")   # A unit says so by itself.
    about = re.sub("^percent", "%", about)
    return f"{name} {takes}{f' ({about})' if about else ''}".strip()


def short(rule):
    """An optional system of a game as one text. Most games use none of them, and every agent reads this list in full.
    `required` names what cannot be left out. The rules in full come from project_inspect, and a wrong value is refused with what fits."""
    fields = {k: in_words(k, v) for k, v in rule["properties"].items() if k != "op"}
    # The four points of a curve are one line, such as grow_a..d.
    def reach(k): return [rule["properties"].get(k, {}).get(n) for n in ("minimum", "maximum")]
    for k in [k for k in fields if k.endswith("_a") and None not in reach(k) and all(reach(k[:-1] + n) == reach(k) for n in "bcd")]:
        fields[k] = f"{k}..d" + fields[k].removeprefix(k)
        fields.update({k[:-1] + n: "" for n in "bcd"})
    op = rule["properties"]["op"]
    about = op.get("description", "").rstrip(".")
    text = (about + ". " if about else "") + "; ".join(v for v in fields.values() if v)
    return {"type": "object", "properties": {"op": {**op, "description": text}, **{k: rule["properties"][k] for k, v in fields.items() if v is None}},
            "required": rule["required"]}


def listing(tools):
    """The schemas for tools/list. A long record appears once, since every client pays for its length.

    Validation always uses the full rules.
    """
    homes = {id(rule): next((n for n in names if n in tools), None) for rule, names in SHARED}
    systems = [name for name in (*game_scene.system_names(), "lamp", "stream", "meadow", "land", "paint", "settle", "clear") if name in OPS]
    told = []

    def brief(rule, tool, key=""):
        if isinstance(rule, list):
            return [brief(v, tool) for v in rule]
        if not isinstance(rule, dict):
            return rule
        if rule is EXPORT_REPLAY:
            return {"type": "object", "description": "project_replay plan. 512 steps/level, 7200 ticks/step, 72000 total."}
        if rule is LEVEL_INPUT:
            return {"type": "object", "description": "One {steps} per level, as above. Empty steps allowed."}
        if rule is HISTORY_INPUT:
            return {"type": "object", "description": "project_replay steps or levels, controls only."}
        if rule is COMPARE_INPUT:
            return obj({"steps": array({"type": "object"}, 1, 20000, description="As project_replay plan.steps.")}, "steps")
        if any(rule is OPS.get(name) for name in systems):
            rule = short(rule)
        if rule is CHARACTER:
            try:
                return listed(game_module().maker().SCHEMA)
            except ValueError as error:
                return {**rule, "description": str(error)}
        # Recovery tokens are opaque results of project_history. Keep the
        # filename patterns in validation, like the hashes below.
        if (tool in ("project_history", "project_revert", "project_merge", "project_compare")
                and key in ("before", "snapshot", "baseline") and "pattern" in rule):
            return {"type": "string"}
        # An agent copies these from an answer. Only a new project needs the rules for its name.
        if (rule is WRITE["revision"] and key in ("revision", "token", "replace", "source_hash")) or rule == CLIP_NAME or (rule is PROJECT["project"] and tool != "project_create"):
            return {"type": "string"}
        # How a group is written is told once, where a placement is added. The server checks it everywhere.
        if key == "group" and rule.get("pattern") == LABELS["group"]["pattern"]:
            if tool != "project_patch" or told:
                return {"type": "string", "maxLength": rule["maxLength"]}
            told.append(key)
        # Each enum of literal strings already enforces type and value
        # in JSON Schema. Keep the type for the server's own validator.
        if rule.get("type") == "string" and rule.get("enum") and all(type(v) is str for v in rule["enum"]):
            return {k: v for k, v in rule.items() if k not in ("type", "default")}
        # Add and edit share the same placement fields. Explain them once
        # while preserving both records and all of their constraints.
        if rule is OPS["edit"]:
            props = {k: {n: v for n, v in field.items() if n != "description"}
                     for k, field in rule["properties"].items()}
            props["op"]["description"] = "Same fields and units as add."
            rule = {**rule, "properties": props}
        home = homes.get(id(rule))
        if home and home != tool:
            return {"type": rule["type"], "description": f"See {home}.",
                    **({"items": {"type": "object"}} if rule["type"] == "array" else {})}
        # The bounds of an ID tell an agent nothing, and dozens of fields hold one.
        if rule.get("maximum") == 2147483646 and rule.get("minimum") in (-128, 1):
            rule = {k: v for k, v in rule.items() if k not in ("minimum", "maximum")}
        # Every choice is an object, so the list says it once for all of them.
        if "oneOf" in rule and all(v.get("type") == "object" for v in rule["oneOf"]):
            return {"type": "object", "oneOf": [{k: v for k, v in brief(one, tool).items() if k != "type"} for one in rule["oneOf"]],
                    **{k: brief(v, tool, k) for k, v in rule.items() if k not in ("type", "oneOf")}}
        # Field defaults stay available in project_inspect operation help.
        # Preserve every closed-object constraint in the discovery response.
        return {k: brief(v, tool, k) for k, v in rule.items()
                if not (k == "default" or k == "required" and v == [] or k == "minItems" and v == 0
                        or k == "additionalProperties" and v is True
                        # No answer ever names a higher ID.
                        or k == "maximum" and v == 2147483646)}
    return {name: (text, brief(spec, name)) for name, (text, spec) in tools.items()}


def numbers(line, columns):
    values = line.split(" ")
    check(len(values) == len(columns) and all(re.fullmatch(r"-?[0-9]{1,10}", v) for v in values),
          "Malformed scene row.")
    result = dict(zip(columns, map(int, values)))
    validate(result, obj(columns))
    return result


@dataclass
class Scene:
    light: dict
    materials: list
    instances: list
    next_id: int
    slots: int = 2
    # None until the scene has gameplay, so older scenes never need the runtime's tables.
    game: object = None
    # Slot to the lamp that its model brings, for new things in a game.
    bring: object = None

    @classmethod
    def parse(cls, raw, slots):
        lines = raw.decode("ascii").strip().splitlines()
        check(len(lines) >= 2 and re.fullmatch(r"PARALLAX [1-6]", lines[0]), "Unsupported scene.")
        version = int(lines[0][-1])
        check(len(raw) <= (GAME_LIMIT if version == 6 else SCENE_LIMIT), "Scene file too large.")
        rows, tail, counts = lines[2:], [], None
        if version == 6:
            check(len(lines) >= 5, "Truncated scene.")
            size = lines[2].count(" ") + 1
            check(4 <= size <= 6 + game_scene.RULES, "Malformed count row in the scene.")
            counts = game_scene.whole(lines[2], size, "count")
            lamps = counts[4] if len(counts) > 4 else 0
            check(1 <= counts[0] <= 128 and 0 <= counts[1] <= counts[0] and 0 <= counts[2] <= game_scene.RULES
                  and 0 <= counts[3] <= game_scene.TEXTS and 0 <= lamps <= counts[0] and (size != 5 or lamps)
                  and (len(lines) == 4 + sum(counts[:5]) or lines[4 + sum(counts[:5]):4 + sum(counts[:5]) + 1] and lines[4 + sum(counts[:5])].startswith("@")),
                  "Row counts do not match the scene.")
            rows, tail = lines[4:4 + counts[0]], lines[4 + counts[0]:4 + sum(counts[:5])]
            sections = lines[4 + sum(counts[:5]):]
        count = len(rows)
        check(count <= (128 if version >= 4 else 16) and (version != 2 or count), "Invalid scene size.")
        fields = LIGHT.copy()
        if version >= 4:
            fields["next_id"] = integer(1, 2147483647)
        for slot in range(game_scene.SLOTS if version == 6 else 8 if version >= 4 else 2 if version == 3 else 0):
            fields.update({f"{k}{slot}": r for k, r in MATERIAL.items()})
        header = numbers(lines[1], fields)
        light = {k: header[k] for k in LIGHT}
        materials = [{k: header.get(f"{k}{i}", -1) for k in MATERIAL} for i in range(game_scene.SLOTS)]
        next_id = header.get("next_id", count + 1)
        fields = LOCATION.copy()
        if version == 1:
            del fields["slot"]
        else:
            fields["slot"] = integer(0, min(slots, game_scene.SLOTS) - 1 if version == 6 else min(slots, 8) - 1 if version >= 4 else 1)
        if version >= 4:
            fields["id"] = integer(1, next_id - 1)
        instances = []
        for i, row in enumerate(rows, 1):
            labels = {}
            if version >= 5:
                tokens = row.rsplit(" ", 2)
                check(len(tokens) == 3 and all(tokens), "Missing object name or group token.")
                row = tokens[0]
                labels = {k: v.replace("~", " ") for k, v in zip(LABELS, tokens[1:]) if v != "-"}
                validate(labels, obj(LABELS))
            item = numbers(row, fields)
            item.update(labels)
            item.setdefault("id", i)
            item.setdefault("slot", 0)
            instances.append(item)
        ids = {p["id"] for p in instances}
        check(len(ids) == count, "Duplicate placement ID.")
        game = None
        if version == 6:
            c, r = counts[1], counts[1] + counts[2]
            t = r + counts[3]
            game = game_scene.Game.parse(lines[3], tail[:c], tail[c:r], tail[r:t], ids, tail[t:], counts[5:], sections)
        return cls(light, materials, instances, next_id, slots, game)

    def encode(self, gameplay=False):
        """Older scenes keep their exact v4 or v5 bytes. gameplay forces the v6 that bin/play reads."""
        # An empty scene beside a large world needs no more than v4, however many models the world has.
        many = self.slots > 8 and (self.instances or any(v != -1 for m in self.materials[8:] for v in m.values()))
        game = gameplay or bool(many) or bool(self.game)
        check(self.instances or not game, "A game scene needs at least one placement. Keep the player.")
        header = [self.light[k] for k in LIGHT] + [self.next_id]
        for material in self.materials[:game_scene.SLOTS if game else 8]:
            header.extend(material[k] for k in MATERIAL)
        named = game or any(LABELS.keys() & p.keys() for p in self.instances)
        lines = ["PARALLAX 6" if game else "PARALLAX 5" if named else "PARALLAX 4", " ".join(map(str, header))]
        rules = (self.game or game_scene.Game()) if game else None
        if game:
            lines += [f"{len(self.instances)} {len(rules.components)} {len(rules.rules)} {len(rules.texts)}"
                      + rules.count_suffix(),
                      " ".join(map(str, rules.setting_values()))]
        for p in self.instances:
            row = [str(p[k]) for k in (*LOCATION, "id")]
            if named:
                row.extend(p.get(k, "-").replace(" ", "~") for k in LABELS)
            lines.append(" ".join(row))
        if game:
            lines += rules.rows()
        raw = ("\n".join(lines) + "\n").encode("ascii")
        check(len(raw) <= (GAME_LIMIT if game else SCENE_LIMIT), "The scene is too large to save.")
        return raw

    def transform(self, op):
        """Rotate in whole metres, then translate. Validate every target before moving any."""
        by_id = {p["id"]: p for p in self.instances}
        for ident in op["ids"]:
            check(ident in by_id, f"Unknown placement ID {ident}.")
        check(all(op.get(k, 0) == int(op.get(k, 0)) for k in ("dx", "dz")), "In a scene things move by whole metres.")
        pivot = by_id[op["ids"][0]]
        x, z = pivot["x"], pivot["z"]
        turns = op.get("turns", 0) % 4
        pending = []
        for ident in op["ids"]:
            p = by_id[ident]
            u, v = p["x"] - x, p["z"] - z
            for _ in range(turns):
                u, v = v, -u
            target = {"x": x + u + int(op.get("dx", 0)), "z": z + v + int(op.get("dz", 0)),
                      "yaw": (p["yaw"] + 90 * turns) % 360}
            for axis in ("x", "z"):
                bounds = LOCATION[axis]
                check(bounds["minimum"] <= target[axis] <= bounds["maximum"],
                      f"Transform would move ID {ident} outside the scene on {axis}.")
            pending.append((p, target))
        for p, target in pending:
            p.update(target)

    def copy(self, op, added):
        """The same things again, moved by whole metres. All or nothing."""
        by_id, news = {p["id"]: p for p in self.instances}, {}
        dx, dz = op.get("dx", 0), op.get("dz", 0)
        check(dx == int(dx) and dz == int(dz), "In a scene things move by whole metres.")
        for ident in op["ids"]:
            check(ident in by_id, f"Unknown placement ID {ident}.")
            for axis, by in (("x", dx), ("z", dz)):
                check(LOCATION[axis]["minimum"] <= by_id[ident][axis] + by <= LOCATION[axis]["maximum"],
                      f"The copy of ID {ident} would stand outside the scene on {axis}.")
        self.room(len(op["ids"]))
        for ident in op["ids"]:
            p = by_id[ident]
            news[ident] = self.next_id
            self.instances.append({**p, "id": self.next_id, "x": p["x"] + int(dx), "z": p["z"] + int(dz)})
            added.append(self.next_id)
            self.next_id += 1
        if self.game is not None:
            self.game.copy(news)

    def room(self, count):
        have = len(self.instances)
        check(have + count <= PLACEMENTS,
              (f"The scene is full: it has {have} placements, and {PLACEMENTS} is the most. " if have == PLACEMENTS else
               f"The scene has {have} placements, and {PLACEMENTS} is the most. {count} more do not fit. ") +
              "Merge scenery that never moves into fewer, larger models: one project_model can hold a whole hedge, fence or house. Then "
              "remove the single pieces first and add the merged ones after.")
        check(self.next_id + count <= 2147483647, "This scene has used up its placement IDs. Start a new project.")

    def apply(self, operations, slots):
        added, removed = [], set()
        self.slots = slots
        operations = game_scene.dug(self, operations)
        for i, op in enumerate(operations):
            nested(f"operations[{i}]", self.change, op, slots, added, removed)
        if self.game is not None:
            self.game.finish(operations, {p["id"] for p in self.instances}, added, removed)
        return added

    def change(self, op, slots, added, removed):
        kind = op["op"]
        check(not kind.startswith("meadow"), "Meadows belong to a large world. Use them in project_patch, project_replay or project_check.")
        check(kind not in ("clear", "land", "paint", "settle"), f"{kind} changes a large world. Use it in project_patch, project_replay or project_check.")
        if kind in game_scene.kinds():
            if self.game is None:
                self.game = game_scene.Game()
            return self.game.apply(op, {p["id"] for p in self.instances}, added)
        most = min(slots, game_scene.SLOTS)
        check(op.get("slot", 0) < most, f"Use an active asset slot, 0 to {most - 1}.")
        # Large worlds take these. Whoever changes a scene directly gets an answer and no rounding.
        check(not op.keys() & FREELY.keys() and all(op[k] == int(op[k]) and LOCATION[k]["minimum"] <= op[k] <= LOCATION[k]["maximum"]
                                                    for k in LOCATION if kind in ("add", "edit") and k in op),
              "In a scene things stand on the ground, on whole metres within 1850 m and with a height of 1 to 100 m.")
        if kind == "light":
            self.light.update({k: op[k] for k in LIGHT if k in op})
        elif kind == "material":
            self.materials[op["slot"]].update({k: op[k] for k in MATERIAL if k in op})
        elif kind == "transform":
            self.transform(op)
        elif kind == "copy":
            self.copy(op, added)
        elif kind == "add":
            self.room(1)
            item = {"id": self.next_id, **{k: int(op.get(k, 0)) for k in LOCATION}}
            self.instances.append(item)
            added.append(self.next_id)
            self.next_id += 1
            lamp = self.bring and self.bring(item["slot"], item["height"])
            if lamp:
                self.game = self.game or game_scene.Game()
                self.game.lamps[item["id"]] = lamp
        else:
            item = next((p for p in self.instances if p["id"] == op["id"]), None)
            check(item is not None, f"Unknown placement ID {op['id']}.")
            if kind == "remove":
                self.instances.remove(item)
                removed.add(op["id"])
                if self.game is not None:
                    self.game.forget(op["id"])
            else:
                item.update({k: int(op[k]) for k in LOCATION if k in op})
        if kind in ("add", "edit"):
            for k in LABELS:
                if op.get(k):
                    item[k] = op[k]
                elif k in op:
                    item.pop(k, None)


def directory(path):
    check(stat.S_ISDIR(path.lstat().st_mode) and path.resolve(strict=True) == path,
          "Use a real local directory without links.")
    return path


def opener_nofollow(path, flags):
    return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)


class Missing(FileNotFoundError, ValueError):
    """A file that a project needs is gone. The text is for the person or agent, like that of any refusal."""


def regular(path, limit):
    try:
        info = path.lstat()
    except FileNotFoundError:
        raise Missing(f"{path.name} is missing. Put a file with this name back into {path.parent.name}/, "
                      "from a copy of the project or by exporting it again.") from None
    why = ("is not a regular file" if not stat.S_ISREG(info.st_mode) else
           "is a hard link, so a change elsewhere would change this project too. Copy the file instead" if info.st_nlink != 1 else
           "is empty" if not info.st_size else
           f"has {info.st_size:,} bytes. The most is {limit:,}" if info.st_size > limit else "")
    check(not why, f"{path.name} {why}.")
    return info


def resource(root, name, suffix):
    check(isinstance(name, str) and len(name) <= 1024 and name.endswith(suffix)
          and not re.search(r"[\\:\x00-\x1f\x7f]", name), "Invalid resource path.")
    parts = name.split("/")
    check(all(p and not p.startswith(".") and not p.endswith((" ", ".")) for p in parts),
          "Unsafe resource component.")
    for part in parts[:-1]:
        root = directory(root / part)
    return root / parts[-1]


@contextmanager
def lock(path, write=False):
    import fcntl
    fd = os.open(directory(path), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        if os.path.lexists(path / CHANGE):
            # Who had the project before was cut off in the middle of a change. See put_all.
            fcntl.flock(fd, fcntl.LOCK_EX)
            settle(path)
            if not write:
                fcntl.flock(fd, fcntl.LOCK_SH)
        check(os.path.samestat(os.fstat(fd), path.lstat()), "Project moved while waiting for lock.")
        if write:
            sweep(path)
        yield
    finally:
        os.close(fd)


# A complete change on its way into the project, and what is still being written or is done with.
CHANGE, PARTIAL = ".mcp-change", ".mcp-save-"
WORK = ".parallax-work-"
# What a process that was killed can leave behind in a project, by folder. Only the holder of the write lock makes these.
REMAINS = (("", PARTIAL + "*"), (".mcp-history", ".record-*"), (".mcp-requests", ".pending-*"),
           ("*.world", ".*.tmp-" + "[0-9a-f]" * 16), ("levels/*.world", ".*.tmp-" + "[0-9a-f]" * 16))


def settle(root):
    """Finish the change of somebody who was cut off, or take it back where that is impossible."""
    if os.path.lexists(root / CHANGE):
        try:
            finish_change(root)
        except (OSError, ValueError):
            if os.path.lexists(root / CHANGE):
                raise


def sweep(root):
    for folder, name in REMAINS:
        for path in root.glob(f"{folder}/{name}" if folder else name):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)


@contextmanager
def scratch(folder):
    """A private folder for one call. It is locked as long as its process lives, so a later call can tell what a killed one left.

    It stands beside the project, where other programs keep things too. Only names of this very form are ever cleared."""
    import fcntl
    for old in folder.glob(WORK + "*"):
        try:
            if (not re.fullmatch(re.escape(WORK) + "[a-z0-9_]{8}", old.name) or not stat.S_ISDIR((info := old.lstat()).st_mode)
                    or info.st_uid != os.getuid() or time.time() - info.st_mtime < 3600):
                continue
            fd = os.open(old, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:
            continue
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass  # Somebody works there.
        finally:
            os.close(fd)
    with tempfile.TemporaryDirectory(dir=folder, prefix=WORK) as path:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)
            yield path
        finally:
            os.close(fd)


def sync_folder(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def put_all(root, files, new=()):
    """Put files of a project in place as one change: all of them or none, also when this process is killed or the disk is full.

    `files` maps each path in the project to its bytes, to a file that has them, or to None, which takes it out. The one that
    makes the others count comes last. Those in `new` must not be there yet. The caller holds the write lock.

    Everything is written beside the project files first. A full disk stops it there, with nothing changed. Then the folder
    with the complete change gets the name CHANGE, and what is left to do only renames. If this process ends in between,
    the next one that locks the project finishes the change."""
    with tempfile.TemporaryDirectory(dir=root, prefix=PARTIAL) as tmp:
        tmp, plan, last = Path(tmp), [], [*files][-1]
        for n, (file, data) in enumerate(files.items()):
            there = os.path.lexists(root / file)
            if there and file in new:
                raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(root / file))
            if data is None and not there:
                continue
            if data is not None:
                write_new(tmp / f"new-{n}", data)
            if there and file != last:
                write_new(tmp / f"old-{n}", root / file)  # In case a later one cannot be put in place.
            plan.append([n, file, data is not None, there])
        write_new(tmp / "plan.json", json.dumps(plan).encode("ascii"))
        sync_folder(tmp)
        os.rename(tmp, root / CHANGE)
    finish_change(root)


def finish_change(root):
    """Carry out what is in CHANGE. If a step fails, all steps before it are taken back, and the error goes on."""
    home = directory(root / CHANGE)
    try:
        plan = json.loads(read(home / "plan.json", 4 << 20))
        check(isinstance(plan, list) and all(isinstance(row, list) and [type(v) for v in row] == [int, str, bool, bool] for row in plan), "")
        for _, file, _, _ in plan:
            # A project may come from anywhere. Its plan can only name files inside of it.
            check(0 < len(file) <= 1024 and not re.search(r"[\\:\x00-\x1f\x7f]", file)
                  and all(part and part[0] != "." for part in file.split("/")), "")
    except ValueError:
        raise ValueError(f"{CHANGE} holds a change that was cut off and cannot be read. Move that folder out of the project, "
                         "then look at the last snapshot in History.") from None
    done, homes = [], []
    try:
        for row in plan:
            n, file, put, there = row
            target = root / file
            for part in reversed(Path(file).parents[:-1]):
                homes.append(root / part)
                if put:
                    (root / part).mkdir(exist_ok=True)
                if os.path.lexists(root / part):
                    directory(root / part)
            made = home / f"new-{n}"
            if put and os.path.lexists(made):
                check(there or not os.path.lexists(target), f"{file} is there already. Move it away, or choose another name.")
                done.append(row)
                os.replace(made, target)
            elif not put and os.path.lexists(target):
                done.append(row)
                target.unlink()
    except (OSError, ValueError):
        for n, file, put, there in reversed(done):
            if there and os.path.lexists(home / f"old-{n}") and not os.path.lexists(home / f"new-{n}"):
                os.rename(home / f"old-{n}", root / file)
            elif not there and not os.path.lexists(home / f"new-{n}"):
                (root / file).unlink(missing_ok=True)
        put_away(home, homes)
        raise
    put_away(home, homes)


def put_away(home, homes):
    """Clear the emptied folders, the inner ones first. The change is over with the new name."""
    homes = sorted(set(homes), key=lambda f: -len(f.parts))
    for folder in homes:
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    for folder in (*(f for f in homes if f.is_dir()), home.parent):
        try:
            sync_folder(folder)
        except OSError:
            pass  # Some file systems cannot. The files themselves are safe.
    done = home.with_name(PARTIAL + secrets.token_hex(8))
    os.rename(home, done)
    shutil.rmtree(done, ignore_errors=True)


def read(path, limit):
    info = regular(path, limit)
    with open(path, "rb", opener=opener_nofollow) as f:
        check(os.path.samestat(info, os.fstat(f.fileno())), "File changed while opening.")
        raw = f.read(limit + 1)
    check(len(raw) == info.st_size, "File changed while reading.")
    return raw


def unique(fields):
    check(len(dict(fields)) == len(fields), "Duplicate manifest key.")
    return dict(fields)


def manifest(raw):
    check(len(raw) <= MANIFEST_LIMIT, "Manifest too large.")
    doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    check(isinstance(doc, dict) and type(doc.get("schema")) is int and doc["schema"] == 1
          and doc.get("engine_version") == "0.1.0" and doc.get("blood_toolchain") in ("0.0.24", "0.0.25", "0.0.26"),
          "Expected schema 1 and engine 0.1.0 / Blood 0.0.24, 0.0.25 or 0.0.26.")
    name = doc.get("project")
    check(isinstance(name, str) and name.strip() and len(name.encode("utf-8")) <= 128
          and not any(ord(c) < 32 for c in name), "Invalid project name.")
    for key in ("world", "look"):
        if key in doc:
            validate({key: doc[key]}, obj(CREATE))
    check(doc.get("play", "free") in ("free", "game", *PLAYABLE), "Invalid project play mode.")
    check(doc.get("world") != "grid" or doc.get("play", "free") in ("free", "game"),
          "The grid requires free or game play.")
    check(doc.get("play") != "game" or doc.get("world") == "grid", "A game runs on the grid world.")
    if doc.get("play") == "tempest":
        roles = doc.get("tempest")
        check(isinstance(roles, dict) and set(roles) == set(TEMPEST)
              and all(type(i) is int and 1 <= i <= 2147483646 for i in roles.values())
              and len(set(roles.values())) == len(TEMPEST),
              "Tempest requires distinct stable IDs for keeper, coil, glass, bench and beacon.")
    if doc.get("play") == "salvage":
        data = doc.get("salvage")
        check(isinstance(data, dict) and set(data) == {"depot", "pods", "mass"}
              and isinstance(data["pods"], list) and 1 <= len(data["pods"]) <= 8
              and type(data["mass"]) is int and 1 <= data["mass"] <= 5,
              "Salvage needs a depot, 1 to 8 pods and integer mass 1 to 5.")
        ids = [data["depot"], *data["pods"]]
        check(all(type(i) is int and 1 <= i <= 2147483646 for i in ids) and len(set(ids)) == len(ids),
              "Use distinct positive Salvage placement IDs.")
    levels(doc)
    keys = [key for key in doc if key in KEYS or re.fullmatch(r"asset[0-9]+", key)]
    check(len(keys) >= 2 and set(keys) == set(KEYS[:len(keys)]), "Use 2 to 512 contiguous model slots.")
    return doc, [doc[k] for k in KEYS[:len(keys)]]


@dataclass(frozen=True)
class ReplayMedia:
    wav: bytes
    png: bytes | None = None


class Conflict(ValueError):
    def __init__(self, revision, issues=None):
        if issues:
            self.details = {"error": "merge_conflict", "revision": revision,
                            "conflicts": issues[:64], "more": len(issues) > 64}
            super().__init__("Merge conflicts. Inspect the conflicting fields before retrying.")
            return
        self.details = {"error": "stale_revision", "revision": revision}
        super().__init__(f"Stale revision. Inspect again and rebase. Current revision {revision}.")


class Project:
    def __init__(self, root):
        self.root = root
        self.meta = read(root / "parallax.json", MANIFEST_LIMIT)
        self.doc, self.slots = manifest(self.meta)
        self.path = resource(root, self.doc.get("scene"), ".pxs")
        self.raw = read(self.path, GAME_LIMIT)
        self.scene = Scene.parse(self.raw, len(self.slots))
        check(not self.scene.game or self.doc.get("play") == "game",
              "Gameplay needs a game project. Call project_make_game first, or create one with template=game.")
        check(self.doc.get("play") != "circuit" or len(self.scene.instances) >= 2,
              "A circuit needs at least two placements.")
        if self.doc.get("play") == "tempest":
            ids = {item["id"] for item in self.scene.instances}
            for role, ident in self.doc["tempest"].items():
                check(ident in ids, f"Tempest {role} ID {ident} is missing.")
        if self.doc.get("play") == "salvage":
            by_id = {item["id"]: item for item in self.scene.instances}
            data = self.doc["salvage"]
            depot = by_id.get(data["depot"])
            check(depot is not None, f"Salvage depot ID {data['depot']} is missing.")
            for ident in data["pods"]:
                pod = by_id.get(ident)
                check(pod is not None, f"Salvage pod ID {ident} is missing.")
                check((pod["x"] - depot["x"])**2 + (pod["z"] - depot["z"])**2 >= 144,
                      f"Salvage pod ID {ident} must be at least 12 m from the depot.")
        # Every scene in play order, as (name, path, scene). The first is the
        # one above, and a project without levels has only that, without a name.
        self.levels, rest = [(levels(self.doc)[0][1], self.path, self.scene)], []
        for n, (path, name) in enumerate(levels(self.doc)[1:], 2):
            try:
                file = resource(root, path, ".pxs")
                rest.append(read(file, GAME_LIMIT))
                self.levels.append((name, file, Scene.parse(rest[-1], len(self.slots))))
            except (OSError, ValueError) as error:
                raise ValueError(f"Level {n}: {getattr(error, "strerror", None) or error}") from None
        if self.doc.get("play") == "game":
            paths = list(self.models())
            for _, _, scene in self.levels:
                scene.bring = lambda slot, height: brought(paths, slot, height)
        # File generations distinguish an undo back to identical bytes from
        # the original revision. A game's own rules are part of every playtest.
        digest = hashlib.sha256(b"\0".join((self.meta, self.raw, *rest)))
        self.code = code_module().state(root) if self.doc.get("play") == "game" else {}
        if self.code:
            digest.update(b"\0game\0" + self.code["code"].get("hash", "invalid").encode())
        # The index of a large world holds the hash of each of its squares.
        worlds = [index for _, path, _ in self.levels if os.path.lexists(index := path.with_suffix(".world") / "index.pxr")]
        for path in worlds:
            directory(path.parent)
            digest.update(read(path, 2 << 20))
        grounds = [file for path in worlds if os.path.lexists(file := path.with_name("ground.png"))]
        for path in (root / "parallax.json", *(path for _, path, _ in self.levels), *self.models(), *worlds, *grounds):
            st = path.lstat()
            # No device number: Btrfs gives a new one with each start of the computer.
            digest.update(repr((st.st_ino, st.st_size, st.st_ctime_ns)).encode())
        self.revision = digest.hexdigest()
        self.raws, self.level = [self.raw, *rest], 1
        self.sounds, self.cues = sounds.listing(self.doc)

    def open(self, level):
        """Work on this level. The revision always covers all of them."""
        check(level <= len(self.levels), "This game has one level." if len(self.levels) == 1 else
              f"This game has {len(self.levels)} levels.")
        self.level, self.raw = level, self.raws[level - 1]
        _, self.path, self.scene = self.levels[level - 1]
        return self

    def reload(self):
        """After something else wrote the scene of a private copy."""
        self.__dict__.update(Project(self.root).open(self.level).__dict__)

    def at(self, level):
        """The same project with another level open."""
        return copy.copy(self).open(level)

    def single(self):
        """A private copy in which the open level is the whole game, because the players open a project at its first scene."""
        if len(self.levels) == 1:
            return self
        dest = Path(tempfile.mkdtemp(dir=self.root.parent, prefix="level-")) / self.root.name
        self.stage(dest)
        doc = {k: v for k, v in self.doc.items() if k != "levels"}
        doc["scene"] = self.path.relative_to(self.root).as_posix()
        (dest / "parallax.json").write_bytes(json.dumps(doc, indent=2).encode())
        return Project(dest)

    def files(self):
        return [path.relative_to(self.root).as_posix() for _, path, _ in self.levels]

    def order(self):
        """The list of levels for an answer. Nothing for a project with one scene."""
        if len(self.levels) == 1:
            return {}
        return {"level": self.level, "levels": [{"level": n, "name": name, "scene": file, "placements": len(scene.instances)}
                                                for n, ((name, _, scene), file) in enumerate(zip(self.levels, self.files()), 1)]}

    def models(self):
        for name in self.slots:
            path = resource(self.root, name, ".glb")
            size = regular(path, MODEL_LIMIT).st_size
            with open(path, "rb", opener=opener_nofollow) as f:
                check(f.read(12) == struct.pack("<4sII", b"glTF", 2, size), "Invalid GLB header.")
            yield path

    def expect(self, expected):
        if expected is not None and self.revision != expected:
            raise Conflict(self.revision)
        return self

    def describe(self):
        web = {}
        if "prefabs" in self.doc:
            web.update(prefab_module().describe(self))
        if "browser" in self.doc:
            try:
                validate(self.doc["browser"], WEB_SETTINGS)
                web["browser"] = self.doc["browser"]
            except ValueError:
                web["browser_error"] = "Invalid browser defaults. Reset with project_web."
        return {**web, "project": self.root.name, "name": self.doc["project"], "revision": self.revision, **self.order(),
                "world": self.doc.get("world", "aster"), "look": self.doc.get("look", "classic"),
                "play": self.doc.get("play", "free"),
                **({"salvage": self.doc["salvage"]} if self.doc.get("play") == "salvage" else {}),
                **({"tempest": self.doc["tempest"]} if self.doc.get("play") == "tempest" else {}),
                "scene": self.files()[self.level - 1], "next_id": self.scene.next_id, "light": self.scene.light,
                "assets": [{"slot": i, "model": name, **(self.scene.materials[i] if i < game_scene.SLOTS else {})}
                           for i, name in enumerate(self.slots)], "instances": self.scene.instances,
                **{k: self.doc[k] for k in ("sounds", "cues", "font") if k in self.doc}, **world_module().overview(self),
                **self.code,
                **({"game": (self.scene.game or game_scene.Game()).describe(), **self.tested()}
                   if self.doc.get("play") == "game" else {})}

    def since(self, old):
        """What a change did, without the scene around it. Values are [before, after]. project_inspect has the rest."""
        named = [[{"name": name, "scene": file} for (name, _, _), file in zip(p.levels, p.files())] for p in (old, self)]
        listed = named[0] != named[1]
        # After a change of the list the same number can mean another scene.
        found = {"levels": named} if listed else review.scene_delta(old.scene, self.scene)
        found["assets"] = [{"slot": i, "model": [a, b]} for i, (a, b) in enumerate(zip_longest(old.slots, self.slots)) if a != b]
        a, b = ({row["id"]: row for row in p.sounds} for p in (old, self))
        found["sounds"] = [[a.get(i), b.get(i)] for i in sorted(a | b) if a.get(i) != b.get(i)]
        found.update({k: [old.doc.get(k), self.doc.get(k)] for k in ("play", "browser", "cues", "font") if old.doc.get(k) != self.doc.get(k)})
        return {"project": self.root.name, "revision": self.revision, **({"level": self.level} if len(self.levels) > 1 and not listed else {}),
                "changes": {k: v for k, v in found.items() if v}, "counts": self.counts(),
                "next_id": self.scene.next_id, **(self.tested() if self.doc.get("play") == "game" else {})}

    def counts(self):
        """How much the scene holds, and how much more fits."""
        game, placed = self.scene.game, len(self.scene.instances)
        return {"placements": placed, "placements_left": PLACEMENTS - placed, **world_module().count(self), "models": len(self.slots),
                "models_left": self.most_models() - len(self.slots),
                **({"components": len(game.components), "rules": len(game.rules), "texts": len(game.texts)} if game else {})}

    def most_models(self):
        """A scene uses 24, and a large world beside it up to 512."""
        return 512 if world_module().may(self) else game_scene.SLOTS

    def tested(self):
        """The last playtest and whether the scene or a model changed since. A damaged record counts as none."""
        try:
            last = json.loads(read(self.root / PLAYTEST, 4096))
            validate(last, PLAYTESTED)
            check(all(re.fullmatch("[a-z]{1,16}", s) and type(n) is int and 0 <= n <= 100 for s, n in last["wins"].items()),
                  "Damaged playtest record.")
        except (OSError, ValueError, RecursionError):
            return {}
        return {"playtest": {**{k: last[k] for k in ("winnable", "asks_nothing", "wins", "seconds") if k in last}, "out_of_date": last["revision"] != self.revision}}

    def remember(self, result):
        """Write the record beside the project. The caller holds the write lock."""
        # Only the hands-off checks measure effort. An unused route or a
        # stopped pilot does not establish that the player can stand idle.
        effortless = any(w["code"] in ("plays_itself", "stand_and_attack") for w in result["warnings"])
        data = {"revision": self.revision, "winnable": result["winnable"], "asks_nothing": effortless,
                "wins": {style: row["win_rate"] for style, row in result["styles"].items()}}
        won = sorted(run["seconds"] for run in result["runs"] if run["status"] == "won")
        if won:
            data["seconds"] = won[len(won) // 2]
        with tempfile.TemporaryDirectory(dir=self.root, prefix=PARTIAL) as tmp:
            write_new(Path(tmp) / "new", json.dumps(data).encode())
            os.replace(Path(tmp) / "new", self.root / PLAYTEST)

    def stage(self, dest):
        dest.mkdir()
        (dest / "parallax.json").write_bytes(self.meta)
        for item in (*(path for _, path, _ in self.levels), *self.models()):
            target = dest / item.relative_to(self.root)
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copyfile(item, target, follow_symlinks=False)
        world_module().stage(self, dest)
        code_module().stage(self.root, dest)
        font_module().bring(self.root, dest, self.doc)


def query(project, args):
    rows = project.scene.instances
    roles = {}
    play = project.doc.get("play")
    if play == "circuit":
        roles = {row["id"]: ("gate", i) for i, row in enumerate(rows, 1)}
    elif play == "salvage":
        spec = project.doc["salvage"]
        roles = {ident: ("pod", i) for i, ident in enumerate(spec["pods"], 1)}
        roles[spec["depot"]] = ("depot", None)
    elif play == "tempest":
        roles = {ident: (role, None) for role, ident in project.doc["tempest"].items()}
    elif project.scene.game:
        roles = {ident: (part["role"], None) for ident, part in project.scene.game.components.items()}

    spatial = args.keys() & {"x", "z", "near_id", "radius"}
    check(spatial in (set(), {"x", "z", "radius"}, {"near_id", "radius"}),
          "Supply x, z and radius together, or near_id and radius.")
    center = args
    if "near_id" in args:
        center = next((row for row in rows if row["id"] == args["near_id"]), None)
        if center is None and world_module().exists(project):
            center = world_module().things(project, [args["near_id"]])[args["near_id"]]
        check(center is not None, "Unknown origin ID.")
    found = []
    for row in rows:
        role, order = roles.get(row["id"], ("scenery", None))
        model = project.slots[row["slot"]]
        path = row.get("group", "")
        group = args.get("group", path)
        if (args.get("role", role) != role or args.get("slot", row["slot"]) != row["slot"]
                or (path != group and not path.startswith(group + "/"))
                or args.get("name", "").lower() not in row.get("name", "").lower()
                or args.get("model", "").lower() not in model.lower()):
            continue
        item = {**row, "role": role, "model": model}
        if order is not None:
            item["order"] = order
        if spatial:
            distance2 = sum((row[k] - center[k]) ** 2 for k in ("x", "z"))
            if row["id"] == args.get("near_id") or distance2 > args["radius"] ** 2:
                continue
            item["distance_m"] = round(distance2 ** .5, 4)
        found.append(item)
    if spatial and world_module().exists(project) and args.get("role", "scenery") == "scenery":
        for item in world_module().near(project, args, center):
            path = item.get("group", "")
            if (item["id"] != args.get("near_id") and args.get("slot", item["slot"]) == item["slot"]
                    and (args.get("group", path) == path or path.startswith(args["group"] + "/"))
                    and args.get("name", "").lower() in item.get("name", "").lower() and args.get("model", "").lower() in item["model"].lower()):
                found.append({**item, "distance_m": round(math.hypot(item["x"] - center["x"], item["z"] - center["z"]), 4)})
    if spatial:
        found.sort(key=lambda item: (item["distance_m"], item["id"]))
    found, count = found[:args.get("limit", 128)], len(found)
    land = world_module().ground(project, center, args["radius"], found) if spatial else {}
    return {"project": project.root.name, "revision": project.revision, "count": count, **land, "matches": found}


def profile(sdk, candidate, args):
    candidate = candidate.single()
    if candidate.doc.get("play") == "game" and args.get("shot", "play") == "play" and "focus_id" not in args:
        return game_module().measure(sdk, candidate, args)
    frames, size, quality = args.get("frames", 120), args.get("size", "1600x900"), args.get("quality", "high")
    command = view_command(sdk, candidate, args) + ["--bench", str(frames), "--profile",
                                                  "--size", size, "--quality", quality]
    stats = subprocess.run(command, cwd=sdk, timeout=90, env=runtime_env(), stdin=subprocess.DEVNULL,
                           capture_output=True)
    text = stats.stdout.decode("ascii", errors="replace")
    fixed = re.search(r"(?m)^Fixed view \| (\d+) frames \| (\d+) ns median \| (\d+) ns p95 "
                      r"\| (\d+) ns p99 \| (\d+) ns max\r?$", text)
    gpu = re.search(r"(?m)^Profile fixed \| (\d+) frames .*? \| (\d+) hitches \| "
                    r"GPU (\d+\.\d+) med / (\d+\.\d+) p95 ms \|", text)
    check(not stats.returncode and fixed and gpu and int(fixed[1]) == int(gpu[1]) == frames,
          "Missing native benchmark. Check SDK, placements, GPU and camera.")
    ms = [int(ns) / 1e6 for ns in fixed.groups()[1:]]
    check(0 < ms[0] and sorted(ms) == ms and int(gpu[2]) <= frames, "Invalid native benchmark.")
    details = stats.stderr.decode("utf-8", errors="replace")
    renderer = next((line[:220] for line in details.splitlines() if line.startswith("GL ")), None)
    stages = re.search(r"avg sim (\d+\.\d+) / stream (\d+\.\d+) / cull (\d+\.\d+) / draw (\d+\.\d+) ms", text)
    budget = args.get("budget_ms", 1000 / 60)
    return {"frames": frames, "warmup": 24, "size": size, "quality": quality,
            "camera": {"shot": "hero", **{k: args[k] for k in CAMERA if k in args}},
            "renderer": renderer, "measurement": "fixed_offscreen", "proposed": "operations" in args,
            "frame_ms": dict(zip(("median", "p95", "p99", "worst"), ms)),
            "hitches_over_16_67_ms": int(gpu[2]), "p95_budget_ms": budget,
            "within_budget": ms[1] <= budget,
            "mean_stage_ms": dict(zip(("sim", "stream", "cull", "draw"), map(float, stages.groups()))) if stages else None,
            "gpu_ms": ({"median": float(gpu[3]), "p95": float(gpu[4])} if float(gpu[3]) > 0 else None)}


def sites(sdk, project, args):
    world = project.doc.get("world", "aster")
    x, z, step = args["x"], args["z"], args["step"]
    cmd = [sdk / "bin" / ("survey" + EXT), "--sites", world, str(x), str(z), str(step)]
    result = subprocess.run(cmd, cwd=sdk, timeout=30, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    check(not result.returncode and len(result.stdout) <= 32768, "Build bin/survey with --sites support.")
    data = json.loads(result.stdout, object_pairs_hook=unique)
    message = "Unexpected terrain survey result."
    check(isinstance(data, dict) and data.get("world") == world and data.get("x") == x
          and data.get("z") == z and data.get("step") == step and type(data.get("seed")) is int
          and data["seed"] == WORLD_SEEDS[world] and isinstance(data.get("sites"), list) and 1 <= len(data["sites"]) <= 81, message)
    for site in data["sites"]:
        check(isinstance(site, dict) and type(site.get("dry")) is bool
              and all(type(site.get(k)) is int and abs(site[k]) <= 1850 for k in ("x", "z"))
              and all(type(site.get(k)) in (int, float) and abs(site[k]) < 1e9
                      for k in ("height", "relief")), message)
    return {**data, "project": project.root.name, "revision": project.revision}


def audit_site(sdk, candidate, args):
    rows = {p["id"]: p for p in candidate.scene.instances}
    ident = args["id"]
    check(ident in rows, "Unknown placement ID after applying the proposed operations.")
    world = candidate.doc.get("world", "aster")
    length, width = args.get("length", 8), args.get("width", 2)
    cmd = [sdk / "bin" / ("survey" + EXT), "--audit-site", world, str(ident), str(length), str(width),
           candidate.path, *candidate.models()]
    result = subprocess.run(cmd, cwd=sdk, timeout=30, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    check(not result.returncode and len(result.stdout) <= 4096,
          "Site audit failed. Check bin/survey, model support and footprint limits in SITE.md.")
    data = json.loads(result.stdout, object_pairs_hook=unique)
    message = "Unexpected site audit result."
    expected = {"seed": WORLD_SEEDS[world],
                "id": ident, "length": length, "width": width}
    check(isinstance(data, dict) and set(data) == {*expected, "world", "half_x", "half_z", "footprint", "approach"}
          and data["world"] == world
          and all(type(data[k]) is int and data[k] == v for k, v in expected.items())
          and all(type(data[k]) in (int, float) and 0.001 <= data[k] <= 100 for k in ("half_x", "half_z")), message)
    for key in ("footprint", "approach"):
        area = data[key]
        check(isinstance(area, dict)
              and set(area) == {"low", "high", "grade", "flooded", "steep", "blocker", "clear"}
              and all(type(area[k]) in (int, float) and abs(area[k]) < 1e9 for k in ("low", "high", "grade"))
              and area["low"] <= area["high"] and area["grade"] >= 0
              and type(area["blocker"]) is int and area["blocker"] != ident
              and (area["blocker"] == 0 or area["blocker"] in rows)
              and area["flooded"] is (area["low"] < 0.5) and area["steep"] is (area["grade"] > 0.5)
              and area["clear"] is (not (area["flooded"] or area["steep"] or area["blocker"])), message)
    return {**data, "placement": rows[ident], "proposed": "operations" in args}


def runtime_env():
    return dict(os.environ, SDL_VIDEO_DRIVER="offscreen", SDL_VIDEODRIVER="offscreen",
                SDL_AUDIO_DRIVER="dummy", __GL_SHADER_DISK_CACHE="0", MESA_SHADER_CACHE_DISABLE="true")


def reason(stderr, *roots):
    """The last line a tool wrote, without the folders of this machine."""
    line = "".join(stderr.decode(errors="replace").strip().splitlines()[-1:])
    for root in sorted({str(r) for r in (*roots, tempfile.gettempdir(), Path.home())}, key=len, reverse=True):
        line = line.replace(root, "")
    line = "".join(c for c in re.sub(r"(?<![^\s'\"(=])/(?:[^/\s'\"]+/)*", "", line) if c.isprintable())
    return " " + line[:240] if line else ""


def invoke(sdk, command, message, timeout=60):
    result = subprocess.run(command, cwd=sdk, timeout=timeout, env=runtime_env(), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    folders = [Path(c).parent for c in map(str, command) if Path(c).is_absolute()]
    check(result.returncode == 0, message + reason(result.stderr, sdk, *folders))


def screenshot(capture):
    image = read(capture, 8 << 20)
    check(image[:8] == b"\x89PNG\r\n\x1a\n" and image[12:24] == struct.pack(">4sII", b"IHDR", 800, 450),
          "Invalid player image.")
    return image


def existing(library, name):
    """The folder of a project that exists. Reveals no more than project_list does."""
    root = library / name
    if not os.path.lexists(root):
        near = get_close_matches(name, library_list(library, "")["projects"], 1)
        check(False, f"There is no project {name}." + (f" Did you mean {near[0]}?" if near else "") + " project_list shows all.")
    return root


def view_command(sdk, project, args):
    cmd = [sdk / "bin" / ("parallax" + EXT), "--play-project", project.root]
    if args.get("shot") == "play":
        check(project.doc.get("play") in PLAYABLE, "The play shot shows a running game, and this project has none.")
        check("focus_id" not in args, "The play shot shows what the player sees. Leave focus_id out, or use another shot.")
    else:
        cmd += ["--shot", args.get("shot", "hero")]
    if "focus_id" in args:
        check(any(p["id"] == args["focus_id"] for p in project.scene.instances),
              "focus_id is absent from the resulting scene.")
        cmd += ["--focus-id", str(args["focus_id"])]
    if "weather" in args:
        cmd += ["--weather", str(args["weather"])]
    if args.get("safe_fx"):
        cmd += ["--safe-fx"]
    if args.get("lit"):  # Only for the review window, where a person judges the look.
        cmd += ["--game-light"]
    return cmd


def render(sdk, project, args, seen=None):
    """Draw a project, or fail if the player cannot. Pass a dict as seen when somebody will look at the picture:
    a game is then shown as its player first sees it, unless the call asks for an editor shot."""
    project = project.single()
    game, asked = project.doc.get("play") == "game", args.get("shot") == "play"
    if game and (asked or seen is not None and not args.keys() & {"shot", "focus_id"}):
        check("focus_id" not in args, "The play shot shows what the player sees. Leave focus_id out, or use another shot.")
        try:
            image = game_module().opening(sdk, project, project.root.parent)
            if seen is not None:
                seen["view"] = "The first moment of the game. project_replay shows later ones."
            return image
        except ValueError:
            if asked:
                raise
    if game and seen is not None and args.get("shot") == "plan" and "focus_id" not in args:
        try:
            image, seen["view"] = game_module().above(sdk, project, project.root.parent)
            return image
        except ValueError:
            pass  # A game that cannot start yet still has a layout to look at.
    if game and seen is not None:
        seen["view"] = "The editor's daylight and grid, not the game. Use shot=play or project_replay for the game."
    capture = project.root.parent / "capture.png"
    cmd = view_command(sdk, project, args) + ["--capture", capture, "--size", "800x450"]
    invoke(sdk, cmd, "Player validation failed. Check dry land, model support and offscreen OpenGL.")
    return screenshot(capture)


def playtest(sdk, project):
    mode = project.doc.get("play")
    check(mode in PLAYABLE, "The QA pilot requires Circuit, Salvage or Tempest.")
    targets = len(project.scene.instances)
    if mode == "salvage":
        targets = len(project.doc["salvage"]["pods"])
    elif mode == "tempest":
        targets = len(TEMPEST)
    capture = project.root.parent / "finish.png"
    cmd = [sdk / "bin" / ("parallax" + EXT), f"--{mode}-replay", project.root,
           "--capture", capture, "--size", "800x450", "--quality", "balanced"]
    inconclusive = {"status": "inconclusive", "total": targets,
                    "message": "The QA pilot reached its time limit. A human may still complete the course."}
    try:
        result = subprocess.run(cmd, cwd=sdk, timeout=45, env=runtime_env(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except subprocess.TimeoutExpired:
        return {**inconclusive, "reason": "process_timeout"}, None
    if result.returncode and b"Course timed out." in result.stderr.splitlines():
        return {**inconclusive, "reason": "course_timeout"}, None
    proof = re.search(rb"(?m)^Course complete \| ([0-9]{1,3})/([0-9]{1,3}) \| "
                      rb"([0-9]{1,10}) points \| ([0-9]{1,8}) ticks\r?$", result.stderr)
    check(not result.returncode and proof, "Project replay failed without a verified finish.")
    completed, total, score, ticks = map(int, proof.groups())
    points = 250 if mode == "salvage" else 100
    check(completed == total == targets and ticks > 0 and score == targets * points,
          "Inconsistent project result.")
    return {"status": "complete", "completed": completed, "total": total, "score": score,
            "ticks": ticks, "ticks_per_second": 120}, screenshot(capture)


def scaffold(sdk, dest, args):
    command = [sys.executable, "-I", "-B", sdk / "tools/px.py", "new", dest,
               "--name", args["project"], "--template", args.get("template", "blank"),
               "--look", args.get("look", "cinematic")]
    # px new owns world defaults for the Hub, CLI and agents.
    if "world" in args:
        check(args["world"] != "grid" or args.get("template", "blank") in ("blank", *GAME_TEMPLATES, "vale", "relay", "keeper"),
              "The grid requires the blank or game template or a browser starter.")
        check(args.get("template") not in GAME_TEMPLATES or args["world"] == "grid", "A game runs on the grid world.")
        command += ["--world", args["world"]]
    if "mass" in args:
        check(args.get("template") == "salvage", "Only Salvage accepts cargo mass.")
        command += ["--mass", str(args["mass"])]
    if args.get("template") in GAME_TEMPLATES:
        game_scene.tables()  # Name a missing runtime before the subprocess hides the reason.
    invoke(sdk, command, "SDK creation failed. Check template, world and package name.")


def add_asset(sdk, project, args, imported=None):
    if args["asset"] == "project_file":
        return intake_module().add_any(sdk, project, args, imported)
    slot = args.get("slot", len(project.slots))
    check("slot" not in args or slot < len(project.slots), "Replace an existing slot or omit slot to append.")
    check(slot < project.most_models(), f"All {project.most_models()} model slots are active. Replace one with project_model.")
    kind, changed = args["asset"], []
    forge = kind.startswith("forge_")
    check(("seed" not in args or forge) and ("stories" not in args or kind == "forge_lookout")
          and ("bays" not in args or kind == "forge_station"), "Invalid Forge options for asset.")
    # Studio strips the random suffix and disambiguates equal titles. Keep
    # the source stem on both the packed GLB and its original glTF archive.
    stem = kind
    if kind in ("project_glb", "project_gltf"):
        stem = args.get("keep_name") or Path(args["file"]).stem
        check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", stem), "Invalid import name.")
        if "slot" not in args:
            stem, changed = intake_module().own_name(project, stem)
    relative = f"models/{stem}_{secrets.token_hex(8)}.glb"
    dest = project.root / relative
    dest.parent.mkdir(exist_ok=True)
    details = {}
    if kind == "project_gltf":
        onto = project.root / project.slots[slot] if "slot" in args else None
        data, archive, report = adopter().gltf_source.convert(imported, onto, "--slot" if onto else "")
        check(report["sha256"] == args["sha256"], "Imported glTF changed.")
        check(args.get("source_hash", report["source_hash"]) == report["source_hash"],
              "A glTF source file changed. Preview again with dry_run.")
        write_new(dest, data)
        details = {k: report[k] for k in ("source_hash", "files", "joined")}
        changed = [*changed, *report["changed"]]
    elif kind == "project_glb":
        check(imported, "Expected a staged model.")
        data, more = adopter().adopt(imported, Path(args["file"]).stem)
        changed = [*changed, *more]
        write_new(dest, data)
        archive = intake_module().origins.pack(args["file"], imported) if data != imported else None
    elif forge:
        cmd = [sdk / "bin" / ("forge" + EXT), dest, "--kind", kind[6:]]
        for opt in ("seed", "bays", "stories"):
            if opt in args:
                cmd.extend(["--" + opt, str(args[opt])])
        invoke(sdk, cmd, "Local Forge generation failed.")
    else:
        shutil.copyfile(sdk / "models" / (kind + ".glb"), dest)
    # Preserve extension fields exactly, including arbitrary-precision numbers.
    if "slot" in args:
        meta = game_module().replace_field(project.meta, KEYS[slot], relative)
    else:
        extra = f',\n  "{KEYS[slot]}": "{relative}"\n}}\n'.encode("ascii")
        meta = project.meta.rstrip()[:-1] + extra
    (project.root / "parallax.json").write_bytes(meta)
    if kind in ("project_glb", "project_gltf"):
        origins = intake_module().origins
        archive, record, told, unknown = origins.keep(archive, data, args["file"], {}, details, args.get("folder"), args.get("before"),
                                                      details.get("joined", False))
        write_new(Path(str(dest) + ".source.zip"), archive)
        if "slot" in args and not details.get("joined"):
            unknown += origins.lost(sdk, project.root / project.slots[slot], dest)
        changed = [*changed, *told]
        details.update(original=relative + ".source.zip", cost=record["cost"], rights=origins.short(record["sources"][-1]["rights"], 400),
                       **({"left_out": unknown} if unknown else {}))
    binding = "replaced_slot" if "slot" in args else "added_slot"
    place = adopter().origin(read(dest, MODEL_LIMIT)) if kind in ("project_glb", "project_gltf") and not details.get("joined") else None
    if place:
        details["origin"], changed = place[0], [*changed, place[1]]
    return {binding: slot, **details, **({"changed": changed} if changed else {})}


def export(sdk, project, out, host="c", *, shadow_lamp=None, weather_transition=None):
    command = [sys.executable, "-I", "-B", sdk / "tools/player.py", project.root, "--out", out]
    if host == "blood":
        command.extend(["--host", "blood"])
    if shadow_lamp is not None:
        command.extend(["--shadow-lamp", str(shadow_lamp)])
    row = None if weather_transition is None else game_module().weather_row(project, weather_transition)
    if row is not None:
        command.extend(["--weather-transition", row])
    invoke(sdk, command,
           "Export failed. Check project data, local host and offscreen OpenGL.", 120)
    code = out / "bin" / ("code" + EXT)
    lamp = out / "bin" / "shadow-lamp.px"
    if shadow_lamp is None:
        check(not os.path.lexists(lamp), "Unexpected shadow lamp in the desktop build.")
    else:
        check(read(lamp, 11) == f"{shadow_lamp}\n".encode("ascii"), "Wrong shadow lamp in the desktop build.")
    weather = out / "bin" / "weather-transition.px"
    if row is None:
        check(not os.path.lexists(weather), "Unexpected weather transition in the desktop build.")
    else:
        check(read(weather, 33) == f"{row}\n".encode("ascii"), "Wrong weather transition in the desktop build.")
    binaries = [p for p in directory(out / "bin").iterdir() if p.name not in ("player.px", lamp.name, weather.name, code.name)]
    own = project.doc.get("play") == "game" and bool(code_module().state(project.root))
    check(own == (code.is_file() and not code.is_symlink()), "The desktop player does not have the code in game/ that this project has now.")
    check(len(binaries) == 1 and binaries[0].is_file() and not binaries[0].is_symlink()
          and (out / "bin/player.px").is_file(), "Player build incomplete.")
    if host == "blood":
        check(read(binaries[0], 64 << 20) == read(sdk / "bin" / ("player" + EXT), 64 << 20),
              "The exported program differs from bin/player. Rebuild the Blood player.")
    return binaries[0].name


# Stop growth instead of deleting a user's restore points. The operator
# can archive an inactive project's history and then resume publication.
STORAGE_LIMITS = {".mcp-history": 2048, ".mcp-baselines": 256, ".mcp-requests": 2048}


def storage(folder, available=False):
    limit = STORAGE_LIMITS[folder.name]
    count = 0
    if os.path.lexists(folder):
        for path in directory(folder).iterdir():
            count += 1
            if count >= limit:
                break
    if available:
        check(count < limit, f"{folder.name} full. Archive older files before writing another entry.")
    return {"capacity": limit, "remaining": limit - count}


def history_plan(project, plan):
    several = len(project.levels) > 1
    check(project.doc.get("play") == "game" and project.doc.get("world") == "grid" and not project.code,
          "Comparing play needs saved data-only grids.")
    if several:
        check(set(plan) == {"levels"} and len(plan["levels"]) <= len(project.levels),
              "Give plan.levels in current play order, starting with level 1.")
    else:
        check(set(plan) == {"steps"}, "Give plan.steps for a single level.")
    parts = plan.get("levels", [plan])
    check(sum(s["ticks"] for part in parts for s in part["steps"]) <= 72000,
          "Use at most 72000 ticks across the recording.")
    return several


def world_receipt(project):
    """Bind a scene to the exact index used for collision. The index stores each square hash."""
    if not world_module().exists(project):
        return b""
    index = directory(world_module().folder(project)) / "index.pxr"
    return (hashlib.sha256(read(index, 2 << 20)).hexdigest() + "\n").encode("ascii")


def check_recorded_world(project, archive):
    stamp = world_receipt(project)
    proof = archive.with_suffix(".pxs.world")
    if not stamp:
        check(not os.path.lexists(proof), "This snapshot requires its streamed world. Restore the original world first.")
        return False
    check(os.path.lexists(proof), "The snapshot has no world receipt. Compare a more recent scene with the same world.")
    check(read(proof, 65) == stamp, "The streamed world changed. Compare scenes saved with the same world index.")
    return True


def square_receipt(project, archive, raw):
    path = history_receipt_path(archive)
    check(os.path.lexists(path), "No square receipt. Compare a recent edit with a world before and after.")
    proof = read(path, (2 << 20) + 195)
    check(len(proof) > 195 and proof[:65] == (hashlib.sha256(raw).hexdigest() + "\n").encode("ascii") and
          proof[130:195] == (hashlib.sha256(proof[195:]).hexdigest() + "\n").encode("ascii"),
          "Invalid square receipt. Restore the snapshot and its matching .world file.")
    check(proof[65:130] == world_receipt(project), "World changed since this edit. Choose the latest square snapshot.")
    return proof


def replay_changes(sdk, root, args):
    """Run off lock using frozen inputs. Discard a result that raced another writer."""
    game = game_module()
    plan = args["plan"]
    check("snapshot" in args and "revision" in args, "Give snapshot and revision with the plan.")
    with tempfile.TemporaryDirectory(prefix=".history-play-") as tmp:
        work = Path(tmp)
        token = args["snapshot"]
        with lock(root):
            current = Project(root).expect(args["revision"])
            several = history_plan(current, plan)
            changes = scene_changes(sdk, current, args)
            archive = directory(root / ".mcp-history") / token
            squares = token.endswith(".pxw")
            limit = 4 << 20 if squares else GAME_LIMIT
            raw = read(archive, limit)
            if squares:
                proof = square_receipt(current, archive, raw)
                streamed = True
            else:
                streamed = check_recorded_world(current, archive)
            current.stage(work / root.name)
        staged = Project(work / root.name)
        payload, _ = game.pack(sdk, staged, work)
        old, saved, recording = work / "before.pxs", work / "after.pxs", work / "plan.json"
        old.write_bytes(raw)
        saved.write_bytes(current.raw)
        # No paths in recordings. Give the reader a private copy of every
        # current scene, in order, and the one that has a prior version.
        more = []
        if several:
            more.append(str(current.level))
            for index, data in enumerate(current.raws):
                copy_path = work / f"level-{index + 1}.pxs"
                copy_path.write_bytes(data)
                more.append(copy_path)
            more.extend(world_module().folders(staged))
        elif streamed:
            more.extend(["--world", world_module().folder(staged)])
        if squares:
            side = work / "before.pxw.world"
            side.write_bytes(proof)
            more.extend(["--squares", side, current.files()[current.level - 1]])
        recording.write_text(json.dumps({**plan, "seed": args.get("seed", 1)}, separators=(",", ":")), encoding="ascii")
        result = subprocess.run([sdk / "bin" / ("parallax" + EXT), "--compare-play", old, saved, payload, recording, *more],
                                cwd=sdk, timeout=30, env=runtime_env(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode and b"exceeds the shared world budget" in result.stderr:
            raise ValueError("Compare play allows 512 squares and 32768 placements per route and per edited pair, "
                             "4 MiB of indices, 16 MiB of square data and 65536 resident collision blocks. "
                             "Replay one level with project_replay.")
        check(result.returncode == 0, "Both scenes must be playable with the current models. Check the snapshot and plan.")
        with lock(root):
            latest = Project(root).expect(current.revision)
            check(read(directory(root / ".mcp-history") / token, limit) == raw, "Snapshot changed. Inspect history again.")
            latest.open(current.level)
            if squares:
                check(square_receipt(latest, archive, raw) == proof, "Square receipt changed. Inspect history again.")
            else:
                check_recorded_world(latest, archive)
        changes["replay"] = json.loads(result.stdout)
        return changes


def scene_changes(sdk, current, args):
    """Compare private inputs in the same Blood reader used by the Studio Changes tray."""
    token = args["snapshot"]
    check("revision" in args and "baselines" not in args and "before" not in args,
          "Compare with snapshot and revision. Leave out baselines and before.")
    bindings = token.endswith(".json")
    check(bindings or token.endswith((".pxs", ".pxw")), "Choose an earlier .pxs, .pxw or .json snapshot.")
    if bindings:
        check("plan" not in args, "Binding snapshots contain no scene. To compare play, choose a .pxs snapshot of a grid.")
        current.open(args.get("level", 1))
    else:
        current.open(snapshot_level(current, token, args.get("level")))
    folder = directory(current.root / ".mcp-history")
    exe = sdk / "bin" / ("parallax" + EXT)
    check(exe.is_file(), "Saved scene comparison needs the Studio executable. Build bin/parallax in the kit.")
    with tempfile.TemporaryDirectory(prefix=".mcp-compare-") as tmp:
        old, new = Path(tmp) / "earlier.pxs", Path(tmp) / "saved.pxs"
        if bindings:
            # The old manifest supplies references only. Never resolve its file paths.
            old, new, scene = Path(tmp) / "earlier.json", Path(tmp) / "saved.json", Path(tmp) / "level.pxs"
            old.write_bytes(read(folder / token, MANIFEST_LIMIT))
            new.write_bytes(current.meta)
            scene.write_bytes(current.raw)
            command = [exe, "--scene-changes", old, new, scene, str(current.level)]
        elif token.endswith(".pxw"):
            regular(folder / token, 4 << 20)
            # Under the same library lock as the revision check. Blood validates the
            # scope, index and every live square before it produces any rows.
            command = [exe, "--world-changes", current.root.resolve(), current.files()[current.level - 1], token]
        else:
            old.write_bytes(read(folder / token, GAME_LIMIT))
            new.write_bytes(current.raw)
            command = [exe, "--scene-changes", old, new]
        result = subprocess.run([*command, str(args.get("offset", 0)), str(args.get("id", 0))],
                                cwd=sdk, timeout=10, env=runtime_env(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    check(result.returncode != 3, "Offset exceeds the change list. Start with offset 0.")
    if bindings:
        check(result.returncode == 0, "Cannot compare these bindings. Check the manifest, model slots, sounds and saved level with stable IDs.")
    elif token.endswith(".pxw"):
        check(result.returncode == 0, "Cannot compare these recorded squares. Check the snapshot (up to 32 squares), scene and world index.")
    check(result.returncode == 0, "Cannot compare these saved scenes. Choose a valid version 4–6 snapshot with stable IDs.")
    changes = json.loads(result.stdout)
    if bindings:
        changes["scope"] = "manifest_and_saved_scene"
    elif token.endswith(".pxw"):
        changes["scope"] = "scene_and_recorded_squares"
    if "id" in args:
        changes["id"] = args["id"]
    if len(current.levels) > 1:
        changes.update(level=current.level, scene=current.files()[current.level - 1])
    return {"revision": current.revision, "snapshot": token, **changes}


def history(root, before=None, baselines=False, scene_marks=None):
    folder = root / (".mcp-baselines" if baselines else ".mcp-history")
    key = "baselines" if baselines else "snapshots"
    token = BASELINE if baselines else SNAPSHOT
    check(before is None or re.fullmatch(token, before), "Page with a token from the same history.")
    capacity = storage(folder)
    if not os.path.lexists(folder):
        return {key: [], "more": False, **capacity}
    entries = heapq.nlargest(65, (p.name for p in directory(folder).iterdir()
                                 if re.fullmatch(token, p.name) and (before is None or p.name < before)
                                 and (scene_marks is None or
                                      (p.suffix in (".pxs", ".pxw") and p.name[32:-4] in scene_marks))
                                 and stat.S_ISREG(p.lstat().st_mode)))
    return {key: entries[:64], "more": len(entries) > 64, **capacity}


def mark(file):
    """Eight digits for a scene file in the name of its snapshots. They stay when levels change places."""
    return hashlib.sha256(file.encode()).hexdigest()[:8]


def snapshot_level(project, snapshot, level):
    """The level that a snapshot belongs to."""
    if snapshot.endswith(".json"):
        return 1
    marks, own = [mark(file) for file in project.files()], snapshot[32:-4].lstrip("-")
    if not own:
        check(len(marks) == 1 or level, "This snapshot is older than the list of levels. Say with level which scene it belongs to.")
        return level or 1
    check(own in marks, "The scene of this snapshot is not in the list of levels now. Bring it back first, with project_level action=add "
                        "and its scene or by reverting the .json snapshot from before it was removed.")
    check(marks.count(own) == 1, "Ambiguous snapshot. Two scene filenames share a mark. Restore from a named backup.")
    found = marks.index(own) + 1
    check(level in (None, found), f"This snapshot belongs to level {found}.")
    return found


# Model paths are readable import names. The old manifest alone cannot prove
# which bytes a name used to hold. A .json.refs neighbor records only slots
# being displaced, in slot order. Studio emits exactly the same UTF-8 bytes.
MODEL_HISTORY_BYTES = 256 << 20
MODEL_HISTORY_LIMIT = 36 << 10  # header + up to 512 lines of slot and SHA-256


def generation(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_ctime_ns


def asset_digest(root, name, suffix, limit, remaining, files):
    path = resource(root, name, suffix)
    info = regular(path, limit)
    check(info.st_size <= remaining, "Too much asset data for one undo. Restore newer snapshots one at a time.")
    digest = hashlib.sha256()
    head = b""
    with open(path, "rb", opener=opener_nofollow) as stream:
        before = generation(info)
        check(generation(os.fstat(stream.fileno())) == before, "Asset changed while opening. Retry.")
        for at in range(0, info.st_size, 65536):
            want = min(65536, info.st_size - at)
            block = stream.read(want)
            check(len(block) == want, "Asset changed while reading. Retry.")
            if not at:
                head = block[:44]
            digest.update(block)
        check(generation(path.lstat()) == before, "Asset changed while reading. Retry.")
    files[name] = before
    return digest.hexdigest(), info.st_size, head


def model_receipt(root, meta, slots, after, files):
    left = MODEL_HISTORY_BYTES
    lines = []
    for slot, name in enumerate(slots):
        if slot < len(after) and after[slot] == name:
            continue
        try:
            digest, size, _ = asset_digest(root, name, ".glb", MODEL_LIMIT, left, files)
        except OSError:
            raise ValueError(f"Cannot read model slot {slot}. Restore the original file before binding it again.") from None
        left -= size
        lines.append(f"{slot} {digest}\n")
    if not lines:
        return b""
    return (f"PARALLAX MODELS 1 {hashlib.sha256(meta).hexdigest()}\n" + "".join(lines)).encode()


def restore_assets(project, path, meta, slots, rows):
    files, receipt = {}, b""
    if slots != project.slots[:len(slots)]:
        proof = path.with_name(path.name + ".refs")
        check(os.path.lexists(proof), "Missing model receipt. Older snapshots can be compared, but restoring an "
              "unverified model is unsafe. Undo later slot changes first or re-import the original with project_add_asset. " + newer(path))
        receipt = read(proof, MODEL_HISTORY_LIMIT)
        check(receipt == model_receipt(project.root, meta, slots, project.slots, files),
              "Historical model bytes, binding or receipt changed. Restore the original bytes or undo later slot changes first. " + newer(path))
    # Sound names already pin a hash. Keep optional originals optional, but
    # never silently reattach a different file under the old name.
    live = {row["id"]: row for row in project.sounds}
    wav_left, source_left = sounds.PROJECT_LIMIT, sounds.ORIGINAL_LIMIT
    for row in rows:
        ident, name = row["id"], row["file"]
        try:
            found = os.path.lexists(resource(project.root, name, ".wav"))
        except FileNotFoundError:
            found = False
        check(found, f"Sound {ident} of that snapshot needs {name}, which is no longer in the project.")
        current = live.get(ident, {})
        if all(current.get(key) == row.get(key) for key in ("file", "kind", "original")):
            continue
        digest, size, head = asset_digest(project.root, name, ".wav", sounds.FILE_LIMIT, wav_left, files)
        sounds.verify(row, head, size, digest)
        wav_left -= size
        if source := row.get("original"):
            suffix = Path(source).suffix
            if not os.path.lexists(resource(project.root, source, suffix)):
                files[source] = None
                continue
            digest, size, _ = asset_digest(project.root, source, suffix, sounds.ORIGINAL_LIMIT, source_left, files)
            check(Path(source).stem[-16:] == digest[:16],
                  f"Sound {ident} original changed. Restore the source file or import it again with project_sound.")
            source_left -= size
    return receipt, files


def recheck_restore(project, snapshot, guarded):
    # Inactive models, sounds and snapshots are outside the live revision.
    # Check them after the unlocked render as well, including dry runs.
    previous, receipt, files = guarded
    path = directory(project.root / ".mcp-history") / snapshot
    check(read(path, MANIFEST_LIMIT) == previous, "Snapshot changed during preview. Inspect history again.")
    if receipt:
        check(read(path.with_name(path.name + ".refs"), MODEL_HISTORY_LIMIT) == receipt,
              "History receipt changed during preview. Inspect history again.")
    for name, before in files.items():
        file = resource(project.root, name, Path(name).suffix)
        check((generation(file.lstat()) if os.path.lexists(file) else None) == before,
              "Historical asset changed during preview. Restore the original file and retry.")


def newer(path):
    """Which snapshots to undo before this one, so that nobody has to guess."""
    late = sorted((f.name for f in path.parent.iterdir() if f.name > path.name and re.fullmatch(SNAPSHOT, f.name)), reverse=True)
    if not late:
        return "Use a newer snapshot."
    more = f" and {len(late) - 24} more after them" if len(late) > 24 else ""
    return f"First revert the newer ones, in this order: {', '.join(late[:24])}{more}. After project_model_remove use the list undo of its answer."


def keep_models(project, path, slots):
    """Refuse to give a slot its old model while placements have moved to or from it since. project_model_remove does that:
    they show the same model as at that time, and the old binding alone would show another one, without a word."""
    now, changed = project.slots, {k for k, name in enumerate(slots) if k >= len(project.slots) or project.slots[k] != name}
    if not changed:
        return
    world, late = world_module(), sorted(f.name for f in path.parent.iterdir()
                                         if f.name > path.name and f.suffix != ".json" and re.fullmatch(SNAPSHOT, f.name))
    for n, file in enumerate(project.files(), 1):
        level, own = project.at(n), (mark(file),) if len(project.levels) > 1 else ("", mark(file))
        # The first snapshot after that moment holds what the change after it found.
        scene, squares, first = None, {}, None
        for name in late:
            if name[32:-4].lstrip("-") not in own:
                continue
            raw = read(path.parent / name, world.SNAPSHOT_LIMIT)
            if name.endswith(".pxw"):
                saved = json.loads(raw)
                raw = saved["scene"].encode()
                for key, text in saved["files"].items():
                    squares.setdefault(key, text or "")
            first, scene = first or name, raw if scene is None else scene
        if first is None:
            continue
        try:
            then = {item["id"]: item["slot"] for item in Scene.parse(scene, max(len(slots), len(now))).instances}
        except ValueError:
            then = {}  # From another project type. It names no slot that could be checked.
        here = {item["id"]: item["slot"] for item in level.scene.instances}
        then.update(world.slots_in(squares.values()))
        here.update(world.slots_in((project.root / key).read_text("ascii") for key in squares if (project.root / key).is_file()))
        wrong = [i for i, k in here.items() if k in changed and i in then and then[i] < len(slots)
                 and now[k] == slots[then[i]] and (k >= len(slots) or slots[k] != now[k])]
        check(not wrong, f"{len(wrong)} placements, such as {wrong[0] if wrong else ''}, changed their slot after that snapshot and would show another model. "
              + newer(path))


def restore(project, staged, snapshot):
    path = directory(project.root / ".mcp-history") / snapshot
    if path.suffix != ".json":
        regular(path, world_module().SNAPSHOT_LIMIT)
        raw = world_module().restore(project, staged, snapshot)
        try:
            previous = Scene.parse(read(path, GAME_LIMIT) if raw is None else raw, len(staged.slots))
        except ValueError as error:
            raise ValueError(f"That scene does not fit the {len(staged.slots)} model slots of now. If models were added "
                             f"after it, revert to the .json snapshot of that time first. {error}") from None
        previous.next_id = max(previous.next_id, staged.scene.next_id)
        if staged.scene.game is not None and staged.scene.game.next_rule_id > 1:
            if previous.game is None:
                previous.game = game_scene.Game()
            previous.game.next_rule_id = max(previous.game.next_rule_id, staged.scene.game.next_rule_id)
        staged.path.write_bytes(previous.encode())
        world_module().settle(staged)
    else:
        previous = read(path, MANIFEST_LIMIT)
        doc, slots = manifest(previous)
        if snapshot.endswith(level_module().LIST_MARK + ".json"):
            return level_module().restore_list(project, staged, path, previous, doc)
        if levels(doc) != levels(staged.doc):
            # A legacy record has no after-state. Never apply two kinds of
            # change together when we cannot prove which one was intended.
            check(level_module().others(doc) == level_module().others(staged.doc),
                  "This older snapshot differs in the level list and other settings. Undo the newer changes separately first.")
        rows = sounds.listing(doc)[0]
        # A browser-only snapshot may undo browser settings on the same slots.
        if slots == staged.slots:
            for d in (doc, staged.doc):
                d.pop("browser", None)
                # Undo project_make_game. Project() refuses it while gameplay exists.
                if d.get("play", "free") in ("free", "game"):
                    d.pop("play", None)
                # Undo a change of the list of levels or sounds.
                for key in ("levels", "scene", "sounds", "cues", "font"):
                    d.pop(key, None)
        # A bindings-only revert must not overwrite unrelated SDK changes.
        for d in (doc, staged.doc):
            for key in KEYS:
                d.pop(key, None)
        check(doc == staged.doc, "Manifest changed since that snapshot. Cannot restore asset bindings. " + newer(path))
        for n, (_, _, scene) in enumerate(staged.levels, 1):
            for item in scene.instances:
                check(item["slot"] < len(slots), f"Placement {item['id']}{' ' + item['name'] if item.get('name') else ''}"
                      + (f" in level {n}" if len(staged.levels) > 1 else "") +
                      f" still uses model slot {item['slot']}, which that snapshot does not have. Remove the placement or give it another slot first.")
        guarded = restore_assets(project, path, previous, slots, rows)
        keep_models(project, path, slots)
        for n, (file, _) in enumerate(levels(json.loads(previous)), 1):
            if not (staged.root / file).exists():
                check(os.path.lexists(project.root / file), f"Level {n} of that snapshot needs {file}, which is no longer in the project.")
                level_module().bring_back(project.root, staged, file)
        for name in slots:
            source = resource(project.root, name, ".glb")
            regular(source, MODEL_LIMIT)
            target = staged.root / name
            target.parent.mkdir(exist_ok=True, parents=True)
            if not target.exists():
                shutil.copyfile(source, target, follow_symlinks=False)
        (staged.root / "parallax.json").write_bytes(previous)
        return previous, *guarded


def dependencies(staged):
    """Fingerprint only the pinned manifest and ordered staged model bytes."""
    digest = hashlib.sha256(staged.meta)
    for path in staged.models():
        with open(path, "rb", opener=opener_nofollow) as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())
    return digest.hexdigest()


BASELINE_HEADER = 160 << 10


def freeze(staged, revision, camera, image):
    # Check that this renderer is compatible before publishing anything.
    review.rgb(image)
    header = {"schema": 1, "project": staged.root.name, "revision": revision,
              "camera": camera, "dependencies": dependencies(staged), "slots": len(staged.slots),
              "scene": staged.raw.decode("ascii"),
              **({"file": staged.files()[staged.level - 1]} if len(staged.levels) > 1 else {})}
    raw = json.dumps(header, separators=(",", ":")).encode("ascii")
    check(len(raw) <= BASELINE_HEADER, "Baseline scene metadata is too large.")
    payload = raw + b"\n" + image
    token = f"{time.time_ns():019d}-{hashlib.sha256(payload).hexdigest()}.pxb"
    temp = staged.root.parent / "approved.pxb"
    write_new(temp, payload)
    return token, temp


def thaw(project, token):
    path = directory(project.root / ".mcp-baselines") / token
    payload = read(path, (8 << 20) + BASELINE_HEADER + 1)
    check(token[20:-4] == hashlib.sha256(payload).hexdigest(), "Baseline content changed.")
    raw, sep, image = payload.partition(b"\n")
    check(sep and len(raw) <= BASELINE_HEADER and image, "Invalid baseline framing.")
    header = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
    validate_header = {"schema": integer(1, 1), "project": pattern(NAME),
                       "revision": WRITE["revision"], "dependencies": WRITE["revision"],
                       "slots": integer(2, game_scene.SLOTS)}
    check(isinstance(header, dict) and {"scene", "camera"} <= header.keys(), "Invalid baseline.")
    camera, text, file = header.pop("camera"), header.pop("scene"), header.pop("file", None)
    check(file in (None, project.files()[project.level - 1]), f"That baseline shows another level, {file}.")
    validate(header, obj(validate_header, *validate_header))
    validate(camera, obj(CAMERA, "shot"))
    check(header["project"] == project.root.name and isinstance(text, str) and len(text) <= GAME_LIMIT,
          "Wrong project or invalid baseline scene.")
    base = Scene.parse(text.encode("ascii"), header["slots"])
    return header, base, camera, image


def rebase(current, staged, baseline, operations):
    header, base, _, _ = baseline
    if header["dependencies"] != dependencies(staged):
        raise Conflict(current.revision, [{"reason": "manifest_or_models_changed"}])
    # A legacy scene has positional IDs. A changed legacy file could refer
    # to completely different objects. V4 and later writes retain the assigned IDs.
    if (not current.raw.startswith((b"PARALLAX 4", b"PARALLAX 5", b"PARALLAX 6"))
            and current.revision != header["revision"]):
        raise Conflict(current.revision, [{"reason": "legacy_positional_ids"}])
    issues = review.conflicts(base, current.scene, operations, current.doc.get("play") == "circuit")
    if issues:
        raise Conflict(current.revision, issues)
    # Translate the proposed row indexes to the rows those IDs occupy now.
    return ({"base_revision": header["revision"], "changes_since_base": review.scene_delta(base, current.scene)},
            game_scene.retarget(base.game, current.scene.game, operations))


def compare(candidate, baseline, args, image):
    header, base, camera, approved = baseline
    metrics, strip = review.compare(approved, image, args.get("tolerance", 8),
                                    args.get("max_changed_pixels", 0), args.get("include_image", True))
    return {**metrics, "baseline": args["baseline"], "base_revision": header["revision"],
            "camera": camera, "proposed": "operations" in args,
            "dependencies_changed": header["dependencies"] != dependencies(candidate),
            "changes": review.scene_delta(base, candidate.scene)}, strip


def layout_warnings(project):
    rows = project.scene.instances
    issues = []
    seen = {}
    for item in rows:
        pos = item["x"], item["z"]
        if pos in seen:
            issues.append({"code": "shared_center", "ids": [seen[pos], item["id"]],
                           "message": "Placements share the same ground point. Check their collision."})
        seen[pos] = item["id"]
    if project.doc.get("play") == "circuit":
        for a, b in zip(rows, rows[1:]):
            d2 = (a["x"] - b["x"])**2 + (a["z"] - b["z"])**2
            if d2 <= 24**2:
                issues.append({"code": "gate_spacing", "ids": [a["id"], b["id"]],
                               "message": "Space consecutive 12 m gate spheres more than 24 m apart."})
    return issues


def diagnose(sdk, library, root, stage, args):
    """Separate content errors from missing host support and advisory playability checks."""
    with lock(root):
        try:
            current = opened(Project(root), "project_diagnose", args)
        except (OSError, ValueError, RecursionError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Check required regular files and paths."
            return {"project": root.name, "status": "invalid", "stage": "load", "message": message}, None
        current.expect(args.get("revision"))
        current.stage(stage)
    result = {"project": root.name, "revision": current.revision, "proposed": "operations" in args,
              **({"level": current.level} if len(current.levels) > 1 else {})}
    staged = Project(stage).open(current.level)
    try:
        if "operations" in args:
            result["added_ids"] = staged.scene.apply(args["operations"], len(staged.slots))
            world_module().check_scenery(staged, world_module().scenery_refs(current.scene.game))
            staged.path.write_bytes(staged.scene.encode())
            staged = Project(stage).open(current.level)
    except ValueError as exc:
        result.update(status="invalid", stage="patch", message=str(exc))
    else:
        issues = layout_warnings(staged)
        if staged.doc.get("play") == "game":
            try:
                issues = [i for i in game_module().issues(sdk, staged, stage.parent) if i.get("level", current.level) == current.level] + issues
            except ValueError as exc:
                issues.append({"code": "no_check", "message": str(exc)})
        result.update(status="warning" if issues else "ok", stage="render", issues=issues)
        try:
            with lock(library, True):
                render(sdk, staged, {"shot": "vista"})
        except (ValueError, OSError, subprocess.TimeoutExpired):
            # A generic native open failure does not prove the project is bad.
            # Probe up to eight affected placements using the actual Blood sampler.
            result.update(status="inconclusive", message="Check the native host, GLBs and offscreen OpenGL.")
            ids = [op["id"] for op in args.get("operations", []) if op["op"] == "edit"]
            ids.extend(result.get("added_ids", []))
            rows = sorted(staged.scene.instances, key=lambda p: p["id"] not in ids)
            result["sampled_ids"] = []
            for item in rows[:8]:
                try:
                    data = sites(sdk, staged, {"x": item["x"], "z": item["z"], "step": 1})
                    site = next(p for p in data["sites"] if (p["x"], p["z"]) == (item["x"], item["z"]))
                except (ValueError, OSError, subprocess.TimeoutExpired, StopIteration):
                    issues.append({"code": "survey_unavailable", "message": "Check bin/survey."})
                    break
                result["sampled_ids"].append(item["id"])
                if not site["dry"]:
                    result.update(status="invalid", message="Move wet placements onto dry land.")
                    issues.append({"code": "wet_site", "id": item["id"], "height_m": site["height"],
                                   "x": item["x"], "z": item["z"]})
    with lock(root):
        Project(root).expect(current.revision)
    return result, None


def opened(project, name, args):
    """The project at the level this call is about. Nobody should change a level by leaving out its number."""
    several = len(project.levels) > 1
    check("level" in args or not several or not (name in LEVEL_FIRST or "operations" in args),
          f"This game has {len(project.levels)} levels. Say with level which one you mean: "
          + ", ".join(f"{n} {name}" for n, (name, _, _) in enumerate(project.levels, 1)) + ".")
    return project.open(args.get("level", 1))


def site_module():
    if __package__:
        from . import site_plan as site
    else:
        import site_plan as site
    return site


def world_module():
    if __package__:
        from . import world_tools
    else:
        import world_tools
    return world_tools


def code_module():
    if __package__:
        from . import code_tools
    else:
        import code_tools
    return code_tools


def prefab_module():
    if __package__:
        from . import prefab_tools
    else:
        import prefab_tools
    return prefab_tools


def level_module():
    if __package__:
        from . import level_tools
    else:
        import level_tools
    return level_tools


def sound_module():
    if __package__:
        from . import sound_tools
    else:
        import sound_tools
    return sound_tools


def moment_module():
    if __package__:
        from . import moment
    else:
        import moment
    return moment


def game_module():
    if __package__:
        from . import game_tools
    else:
        import game_tools
    return game_tools


def brought(paths, slot, height):
    """The lamp that a model brings, for an object this high."""
    found = adopter().lamp_of(read(paths[slot], MODEL_LIMIT)) if slot < len(paths) else None
    if not found:
        return None
    try:
        lamp = {**game_scene.tables().defaults("lamps"), **found, "reach": min(max(round(found["reach"] * height / 10), 1), 500)}
        validate({"op": "lamp", "id": 1, **lamp}, game_scene.tables().operations()["lamp"])
        return lamp
    except (ValueError, KeyError, TypeError):
        return None  # Written by hand, and wrong. The object works without it.


def font_module():
    if __package__:
        from . import font_tools
    else:
        import font_tools
    return font_tools


def intake_module():
    if __package__:
        from . import intake_tools
    else:
        import intake_tools
    return intake_tools


def adopter():
    if __package__:
        from . import adopt_glb
    else:
        import adopt_glb
    return adopt_glb


def generators():
    if __package__:
        from . import generate
    else:
        import generate
    return generate


def write_new(path, data):
    with path.open("xb") as stream:
        try:
            if isinstance(data, Path):
                with data.open("rb") as source:
                    shutil.copyfileobj(source, stream)
            else:
                stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except OSError:
            if os.path.samestat(os.fstat(stream.fileno()), path.lstat()):
                path.unlink()
            raise


# Optional durable acknowledgements for project_patch. Both lookups and
# publication use the same directory lock as the scene. Client keys never
# become file names. Nothing here grants permission to write a stale scene.
REQUEST_LIMIT = 8192
REQUEST_RESULT = obj({"fingerprint": WRITE["revision"], "revision": WRITE["revision"],
                      "snapshot": pattern(SNAPSHOT), "added_ids": array(IDENTIFIER, 0, 512),
                      "more_ids": BOOL}, "fingerprint", "revision", "snapshot", "added_ids", "more_ids")


class RequestConflict(Conflict):
    def __init__(self, revision, key, reason, message):
        ValueError.__init__(self, message)
        self.details = {"error": reason, "revision": revision, "request_id": key}


class PatchRequest:
    def __init__(self, root, args):
        # Keep the original fingerprint format. Linked groups have a
        # disjoint action set and a name even for update and release.
        self.level = args if "action" in args else None
        self.key = args["request_id"]
        self.base = args["revision"]
        self.folder = root / ".mcp-requests"
        self.path = self.folder / (hashlib.sha256(self.key.encode("ascii")).hexdigest() + ".json")
        body = json.dumps({k: v for k, v in args.items() if k != "dry_run"},
                          ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))
        self.fingerprint = hashlib.sha256(body.encode("ascii")).hexdigest()
        self.claim = (self.fingerprint + "\n").encode("ascii")

    def lookup(self, current):
        if not os.path.lexists(self.folder):
            return None
        directory(self.folder)
        if not os.path.lexists(self.path):
            return None
        try:
            raw = read(self.path, REQUEST_LIMIT)
            saved = json.loads(raw.decode("ascii"), object_pairs_hook=unique)
            validate(saved, REQUEST_RESULT)
        except (OSError, ValueError, RecursionError):
            raise RequestConflict(current.revision, self.key, "request_unconfirmed",
                                  "Incomplete or invalid edit receipt. Nothing retried. Inspect this revision and History before editing again.") from None
        if saved["fingerprint"] != self.fingerprint:
            raise RequestConflict(current.revision, self.key, "request_conflict",
                                  "This request_id belongs to different arguments. Inspect first and use a new ID for a new edit.")
        if current.revision != saved["revision"]:
            error = RequestConflict(current.revision, self.key, "stale_revision",
                                    f"Already applied at {saved['revision']} (snapshot {saved['snapshot']}). "
                                    "The project has changed since. Inspect History and do not reapply this edit.")
            error.details.update(applied_revision=saved["revision"], snapshot=saved["snapshot"])
            raise error
        answer = {"project": current.root.name, "request_id": self.key, "repeated": True,
                  "base_revision": self.base, "revision": saved["revision"], "snapshot": saved["snapshot"]}
        if self.level:
            if self.level["action"] in ("create", "place", "update", "release", "reset"):
                module = prefab_module()
                answer.update(module.summary(module.registry(current), self.level), **module.describe(current))
                return answer
            # This is exactly the saved revision, including order and names.
            # Recover it without replaying a converter or opening removed files.
            answer["levels"] = level_module().listing(current)
            if self.level["action"] != "remove":
                answer["level"] = self.level.get("to", self.level["level"] if self.level["action"] == "rename" else len(current.levels))
        else:
            answer.update(added_ids=saved["added_ids"], more_ids=saved["more_ids"])
        return answer

    def reserve(self):
        self.folder.mkdir(exist_ok=True, mode=0o700)
        storage(directory(self.folder), available=True)
        # An interrupted publication must be distinguishable from a new
        # request, even after a client restarts and loses the response.
        write_new(self.path, self.claim)
        self.sync()

    def sync(self):
        fd = os.open(directory(self.folder), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def finish(self, result, ids):
        record = {"fingerprint": self.fingerprint, "revision": result["revision"], "snapshot": result["snapshot"],
                  "added_ids": ids[:512], "more_ids": len(ids) > 512}
        validate(record, REQUEST_RESULT)
        raw = json.dumps(record, separators=(",", ":")).encode("ascii")
        check(len(raw) <= REQUEST_LIMIT, "Edit receipt too large.")
        with tempfile.TemporaryDirectory(dir=directory(self.folder), prefix=".pending-") as tmp:
            candidate = Path(tmp) / "receipt"
            write_new(candidate, raw)
            check(read(self.path, REQUEST_LIMIT) == self.claim, "Edit receipt changed before confirmation.")
            os.replace(candidate, self.path)
        self.sync()


def snapshot_name(project, suffix):
    """A name for what is saved before a change to the open level or, with .json, to the project file."""
    scene = f"-{mark(project.files()[project.level - 1])}" if suffix != ".json" and len(project.levels) > 1 else ""
    return f"{time.time_ns():019d}-{secrets.token_hex(6)}{scene}{suffix}"


def history_receipt_path(snapshot):
    suffix = ".world" if snapshot.suffix in (".pxs", ".pxw") else ".refs"
    return snapshot.with_name(snapshot.name + suffix)


def save_snapshot(snapshot, old, receipt):
    if not receipt:
        write_new(snapshot, old)
        return
    # Publish the receipt before exposing the snapshot. Both links are
    # exclusive. A collision must not consume or replace an existing file.
    proof = history_receipt_path(snapshot)
    with tempfile.TemporaryDirectory(dir=snapshot.parent, prefix=".record-") as tmp:
        text, refs = Path(tmp) / "manifest", Path(tmp) / "refs"
        write_new(text, old)
        write_new(refs, receipt)
        os.link(refs, proof)
        try:
            os.link(text, snapshot)
        except OSError:
            proof.unlink()
            raise


def commit(original, candidate, add, token=None, request=None):
    # Squares have a snapshot of their own kind. An index alone only follows a change of the models.
    world = world_module().changed(original, candidate)
    if (any(world.values()) or world_module().regrown(original, candidate)) and original.meta == candidate.meta:
        return world_module().commit(original, candidate, world, request)
    check(not any(square and os.path.lexists(original.root / file) for file, square in world.items()), "One change at a time: the project or its world.")
    meta = original.meta != candidate.meta
    target = original.root / "parallax.json" if meta else original.path
    old, new = (original.meta, candidate.meta) if meta else (original.raw, candidate.raw)
    check(old != new, "No change to publish.")
    folder = original.root / ".mcp-history"
    folder.mkdir(exist_ok=True, mode=0o700)
    token = token or snapshot_name(original, target.suffix)
    list_change = meta and (levels(original.doc) != levels(candidate.doc)
                            or original.doc.get("prefabs") != candidate.doc.get("prefabs"))
    if list_change:
        token = token[:-5] + level_module().LIST_MARK + ".json"
    check(re.fullmatch(SNAPSHOT, token) and token.endswith(target.suffix), "Invalid snapshot name.")
    room = storage(folder, available=True)["remaining"]
    snapshot = directory(folder) / token
    receipt = b""
    if list_change:
        check(original.slots == candidate.slots, "Restore the models and the list of levels in separate steps.")
        level_module().check_space(folder)
        receipt = level_module().receipt(original, candidate)
    elif meta and original.slots != candidate.slots[:len(original.slots)]:
        check(room >= 2, ".mcp-history needs space for the snapshot and model receipt. Archive older pairs first.")
        receipt = model_receipt(original.root, old, original.slots, candidate.slots, {})
    elif not meta and world_module().exists(original):
        check(room >= 2, ".mcp-history needs space for the scene and world receipt. Archive older pairs first.")
        receipt = world_receipt(original)
    # A new immutable model becomes visible to the engine only when the
    # manifest switches. Never delete a user model on revert or rollback.
    if request:
        request.reserve()
    save_snapshot(snapshot, old, receipt)
    try:
        files = {}
        if meta:
            # A new level, sound or model is a new file, which nothing uses until the manifest names it.
            fresh = [f for f in candidate.files() if not os.path.lexists(original.root / f)]
            fresh += [*sound_module().new_files(original, candidate), *font_module().new_files(original, candidate)]
            for relative in candidate.slots if add else ():
                if relative not in original.slots:
                    kept = relative + ".source.zip"
                    fresh += [relative, *([kept] if (candidate.root / kept).is_file() else ())]
            files = {relative: candidate.root / relative for relative in fresh}
        # Model changes also refresh the world index.
        files.update(world_module().written(candidate, world))
        files[target.relative_to(original.root).as_posix()] = new
        put_all(original.root, files, new=fresh if meta else ())
    except (OSError, ValueError):
        snapshot.unlink()
        if receipt:
            history_receipt_path(snapshot).unlink()
        raise
    return token


def library_list(library, after):
    found = []
    for path in sorted(library.iterdir()):
        if not re.fullmatch(NAME, path.name) or path.name <= after:
            continue
        try:
            with lock(path):
                Project(path)
        except (OSError, ValueError, RecursionError):
            continue
        found.append(path.name)
        if len(found) > 64:
            break
    return {"projects": found[:64], "more": len(found) > 64}


def library_path(configured):
    check(os.name == "posix", "Project MCP requires POSIX directory locks.")
    check(configured and Path(configured).is_absolute() and Path(configured).parent != Path(configured),
          "Set PARALLAX_PROJECTS to an existing absolute project library.")
    return directory(Path(configured))


def destination_id(path, saved=None, verified=None):
    """Identify one directory. A device number can change on reboot, so
    new setups use the filesystem ID. A legacy setup can retain its public
    ID only on the exact old device or after setup verified that ID there.
    Discovery never rewrites a library or guesses another device."""
    path = Path(path).resolve(strict=True)
    info = path.stat()
    check(stat.S_ISDIR(info.st_mode), "Expected a games folder.")

    def named(number):
        return hashlib.sha256(os.fsencode(path) + f"\0{number}:{info.st_ino}".encode("ascii")).hexdigest()[:32]

    fsid = os.statvfs(path).f_fsid
    # Some filesystems do not supply a persistent ID. In that case
    # retain the device check, even if the next reboot needs a relink.
    now = named(f"fs{fsid}" if fsid else info.st_dev)
    if not isinstance(saved, str) or not re.fullmatch("[0-9a-f]{32}", saved) or saved == now:
        return now
    if verified is not None:
        return saved if verified == now else now
    return saved if saved == named(info.st_dev) else now


def recorded_destination(path, record):
    return destination_id(path, record.get("destination_id"), record.get("verified_destination"))


def _setup_record(path):
    """Old and unmanaged libraries remain readable without writing setup data."""
    try:
        marker = directory(Path(path) / ".parallax") / "games.json"
        data = json.loads(read(marker, 65536).decode("utf-8"), object_pairs_hook=unique)
        if isinstance(data, dict) and data.get("made_by") == "px start":
            token = data.get("library_id")
            if isinstance(token, str) and re.fullmatch("[0-9a-f]{32}", token):
                return data
    except (OSError, ValueError, RuntimeError):
        pass
    return {}


def library_id(path):
    return _setup_record(path).get("library_id")


def check_binding(configured, role, client, expected_id, expected_destination):
    """Recheck a managed connection on each invocation, including after a role change."""
    if __package__:
        from . import connect as settings
    else:
        import connect as settings
    try:
        library = library_path(configured)
        record = _setup_record(library)
        clients = record.get("clients")
        check(client and expected_id and expected_destination and record.get("library_id") == expected_id
              and record.get("destination_id") == expected_destination
              == recorded_destination(library, record)
              and record.get("engine") == str(settings.ROOT), "Library or engine changed.")
        check(isinstance(clients, dict) and role in ("author", "worker") and clients.get(client) == role,
              "Setup access changed.")
        # A separate px connect --write may have changed access since setup.
        spec = settings.CLIENTS.get(client)
        check(spec and spec.get("folder"), "Unknown client.")
        path = settings.target(spec, library, None)
        check(path in {library / name for name in spec["folder"]}, "Unexpected settings location.")
        entry = settings.saved_entry(spec, read(path, 8 << 20).decode("utf-8"))
        check(entry and settings.entry_role(entry) == role, "Client access changed.")
        command, args = entry.get("command"), entry.get("args")
        if spec.get("env_field") == "environment":  # OpenCode stores the whole command as an array.
            check(isinstance(command, list) and command and args is None, "Invalid client command.")
            command, args = command[0], command[1:]
        check(isinstance(command, str) and command and args == ["-I", "-B", str(settings.ROOT / "tools/parallax_mcp.py")],
              "Kit changed.")
        env = entry.get(spec.get("env_field", "env"), {})
        check(env.get("PARALLAX_PROJECTS") == str(library) and env.get("PARALLAX_CLIENT") == client
              and env.get("PARALLAX_LIBRARY_ID") == expected_id
              and env.get("PARALLAX_DESTINATION_ID") == expected_destination, "Client folder changed.")
    except (OSError, ValueError, RuntimeError):
        raise ValueError("Cannot verify this games folder and access. Please run setup and restart your client.") from None


def decide(sdk, configured, args, reviewed, listed):
    validate(args, DECIDE[1])
    key = args["project"], args["token"], args["revision"]
    check(reviewed == key or (args["decision"] == "reject" and key in listed),
          "Review this exact project, token and revision on this connection with difference=true "
          "and include_image=true before deciding. To reject a conflict, refresh project_proposals.")
    if __package__:
        from . import team
    else:
        import team
    root = library_path(configured) / args["project"]
    return team.decide(sdk, root, args["token"], args["revision"],
                       args["decision"] == "approve", structured=True)


def listen(sdk, root, args):
    """Read a single immutable import. No private project copy, mixer or device is needed."""
    ident, mode = args["id"], args.get("mode", "player")
    with lock(root):
        current = Project(root).expect(args["revision"])
        check(current.doc.get("play") == "game", "Only a game has imported sounds.")
        row = next((r for r in current.sounds if r["id"] == ident), None)
        check(row, f"There is no sound {ident}. Check sounds in project_inspect.")
        limit = 44 + sounds.SECONDS[row["kind"]] * 48000 * 4
        try:
            path = resource(root, row["file"], ".wav")
            before = regular(path, limit)
            folder = os.open(path.parent, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
            try:
                flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
                with os.fdopen(os.open(path.name, flags, dir_fd=folder), "rb") as file:
                    check(os.path.samestat(before, os.fstat(file.fileno())), "File changed while opening. Try again.")
                    span, clip = sounds.excerpt(row, file, before.st_size, args.get("start_ms", 0), args.get("duration_ms", 2000))
            finally:
                os.close(folder)
        except OSError:
            raise ValueError(f"Cannot read sound {ident}. Import it again with project_sound.") from None
        except ValueError as error:
            raise ValueError(f"Sound {ident}: {error}") from None
    # The Blood tool only receives those bytes. Do not block an edit during processing.
    levels, wav = sounds.audition(sdk / "bin" / ("sound" + EXT), row, mode, clip)
    with lock(root):
        Project(root).expect(current.revision)
        changed = f"Sound {ident} changed while listening. Inspect again and retry."
        try:
            after = regular(resource(root, row["file"], ".wav"), limit)
        except (OSError, ValueError):
            raise ValueError(changed) from None
        check(os.path.samestat(before, after) and before.st_ctime_ns == after.st_ctime_ns, changed)
    return {"project": root.name, "revision": current.revision, "id": ident, "name": row["name"],
            "kind": row["kind"], "volume": row["volume"], "mode": mode, **span, **levels}, wav


def describe_operation(current, selector):
    """Use the live validator, including the columns supplied by bin/play."""
    base = {"project": current.root.name, "revision": current.revision, "level": current.level}
    if selector == "list":
        return {**base, "operations": list(OPS), "limit": OPERATIONS["maxItems"],
                "next": 'Use operation="component" for its fields or "component.speed" for one field.'}
    if selector == "models":
        return {**base, **intake_module().origins.listing(current)}
    kind, _, field = selector.partition(".")
    check(kind in OPS, f"Unknown operation. Use one of {names(OPS)}.")
    schema = OPS[kind]
    fields = schema["properties"]
    check(not field or field in fields, f"Unknown {kind} field. Use one of {names(fields)}.")
    answer = {**base, "operation": kind, "required": list(schema["required"]),
              "fields": {field: fields[field]} if field else fields,
              **operation_requirements(kind, schema)}
    if kind in game_scene.KINDS and current.doc.get("play") != "game":
        answer["requires"] = "Call project_make_game first or use a game project."
    return answer


def call(sdk, configured, name, args, *, role=None, one_shot=False):
    preview = name == "project_web_preview"
    readonly = name in READ_ONLY or preview
    validate(args, WEB_PREVIEW[1] if preview else TOOLS[name][1])
    if preview:
        check(os.environ.get("PARALLAX_WEB_PREVIEW") == "1", "Browser inspection is disabled.")
        check(sum(s["frames"] for s in args.get("steps", [])) <= 360, "Preview exceeds 360 frames.")
    library = library_path(configured)
    if name == "project_list":
        page = library_list(library, args.get("after", ""))
        if args.get("include_access"):
            check(role in ("author", "worker", "lead"), "Check access through the running Parallax server.")
            record = _setup_record(library)
            page["access"] = {"library_id": record.get("library_id"),
                              "destination_id": recorded_destination(library, record),
                              "role": role, "session": "one-shot" if one_shot else "persistent"}
        return page, None

    root = library / args["project"] if name == "project_create" else existing(library, args["project"])
    if name == "project_prefab":
        return prefab_module().run(sdk, root, args)
    if name == "project_listen":
        return listen(sdk, root, args)
    if name in TEAM_TOOLS:
        if __package__:
            from . import team
        else:
            import team
        return team.tool(sdk, root, name, args)
    if name == "project_query":
        with lock(root):
            current = opened(Project(root).expect(args.get("revision")), name, args)
            found = query(current, args)
            return {**found, **({"level": current.level} if len(current.levels) > 1 else {})}, None
    if name == "project_history":
        check("seed" not in args or "plan" in args, "Use seed with a plan.")
        if "plan" in args:
            return replay_changes(sdk, root, args), None
    if name in ("project_history", "project_inspect"):
        with lock(root):
            current = Project(root).open(args.get("level", 1))
            if name == "project_history":
                current.expect(args.get("revision"))
                if "snapshot" in args:
                    return scene_changes(sdk, current, args), None
                check("offset" not in args and "id" not in args, "Use offset or id with snapshot. Page with before.")
                scope = None
                if "level" in args:
                    check(not args.get("baselines"), "List baselines without level.")
                    marks = [mark(file) for file in current.files()]
                    own = marks[current.level - 1]
                    check(marks.count(own) == 1, "Ambiguous level. Two scene filenames share a mark.")
                    # A singleton can be what remains after a campaign lost
                    # its original scene. Never guess where an unmarked save belongs.
                    scope = {"-" + own}
            if name == "project_inspect" and "operation" in args:
                return describe_operation(current, args["operation"]), None
            result = {**current.describe(), **moment_module().summary(root)} if name == "project_inspect" else {
                "revision": current.revision, **history(root, args.get("before"), args.get("baselines", False), scope),
                **({"level": current.level} if scope is not None else {}),
                **({"scenes": {mark(file): f"level {n}, {row[0]}" for n, (row, file) in enumerate(zip(current.levels, current.files()), 1)}}
                   if len(current.levels) > 1 else {})}
            return result, None
    if name == "project_sites":
        with lock(root):
            current = Project(root).expect(args.get("revision"))
        result = sites(sdk, current, args)
        with lock(root):
            Project(root).expect(current.revision)
        return result, None
    made = None
    if name == "project_generate":
        def picture(file):
            check(os.path.lexists(root / "imports" / file), f"There is no picture {file} in the imports folder of {root.name}.")
            return read(resource(root, "imports/" + file, tuple(generators().PICTURES)), generators().PICTURE_LIMIT)
        report, made = generators().tool(library, root.name, args, picture)
        if made is None:
            return report, None

    with scratch(library) as tmp:
        stage = Path(tmp) / root.name
        if name == "project_show":
            return moment_module().show(sdk, root, args, Path(tmp)), None
        if name == "project_diagnose":
            return diagnose(sdk, library, root, stage, args)
        if name == "project_code":
            return code_module().tool(sdk, root, args, Path(tmp)), None
        if name == "project_model_remove":
            return game_module().remove_model(root, stage, args), None
        if name == "project_create":
            with lock(library, True):
                check(not os.path.lexists(root), "Project destination already exists.")
                scaffold(sdk, stage, args)
                seen = {} if args.get("include_image") else None
                image = render(sdk, Project(stage), args, seen)
                check(not os.path.lexists(root), "Project destination already exists.")
                publish(stage, root)
                saving = {"saving": SAVING, "losing": LOSING} if Project(root).doc.get("play") == "game" else {}
                return {**Project(root).describe(), **saving, **(seen or {})}, image if args.get("include_image") else None

        extra, operations = {}, args.get("operations")
        configure = name == "project_web"
        browser = preview or configure or (name == "project_export" and args.get("target") == "browser")
        imported = None
        check(browser or not {"web", "format"} & args.keys(), "Select target=browser for web settings.")
        if browser:
            if __package__:
                from . import web_export
            else:
                import web_export
        room = {}
        if name == "project_character":
            args, room = game_module().make_room(root, stage, args)
        elif name == "project_add_asset" and args.get("how", {}).get("use") == "ground" and "slot" not in args and "replace_model" not in args:
            before = args
            args, room = game_module().make_room(root, stage, args)
            if "slot" in args and "slot" not in before:
                args["fresh"] = True   # A new model in a slot that has just become free.
        request = PatchRequest(root, args) if name in ("project_patch", "project_level") and "request_id" in args and not args.get("dry_run") else None
        with lock(root):
            current = Project(root)
            if request and (repeat := request.lookup(current)):
                return repeat, None
            current.expect(args.get("revision"))
            if name == "project_revert":
                current.open(snapshot_level(current, args["snapshot"], args.get("level")))
            elif name != "project_level":
                opened(current, name, args)
            several = len(current.levels) > 1
            game = name == "project_export" and current.doc.get("play") == "game"
            if name == "project_export" and "weather_transition" in args:
                check(game, "Use weather_transition on one grid game.")
                game_module().weather_row(current, args["weather_transition"])
            if name == "project_export" and "shadow_lamp" in args:
                check(game, "Use shadow_lamp on a single-level grid game.")
                game_module().validate_shadow_lamp(current, args["shadow_lamp"])
            if name == "project_export" and ("backend" in args or "gpu_effects" in args or "gpu_contacts" in args or "gpu_cull" in args or "gpu_light" in args):
                check(game and browser, "backend selects a browser game renderer. Use target=browser on a game or omit backend.")
                check(not args.get("gpu_effects") or args.get("backend") == "webgpu",
                      "Use backend=webgpu with gpu_effects.")
                check("gpu_light" not in args or args.get("backend") == "webgpu", "Use backend=webgpu with gpu_light or omit it.")
                game_module().validate_contacts(current, args.get("gpu_effects"), args.get("gpu_contacts"))
                if args.get("gpu_cull"):
                    check(args.get("backend") == "webgpu" and world_module().in_game(current),
                          "Use gpu_cull with backend=webgpu on a streamed game or omit it.")
            if name == "project_export" and "host" in args:
                check(not browser, "host selects a native player. Omit it for target=browser.")
                if args["host"] == "blood":
                    check(game and current.doc.get("world") == "grid", "host=blood supports grid games. Choose host=c for this project.")
                    check((sdk / "bin" / ("player" + EXT)).is_file(), "The Blood player needs make bin/player. Or choose host=c.")
            check("model_mb" not in args or game and browser, "model_mb limits the models of a browser game. Use target=browser.")
            check(browser or game or "replay" not in args, "Select target=browser for web settings.")
            check(not game or "web" not in args,
                  "A game takes its look, texts and music from the scene. Use format and backend for a browser export.")
            check(current.doc.get("play") != "game" or not (configure or preview),
                  "A game takes its look, texts and music from the scene. Change them with project_patch, and see it in the "
                  "browser with project_replay host=browser.")
            if browser and not game:
                settings = args.get("web", current.doc.get("browser", {}))
                music = web_export.score(current, settings)
                character = web_export.character(current, settings)
            if name == "project_add_asset":
                kind = args["asset"]
                args, imported = intake_module().ready(root, current, args)
                check("source_hash" not in args or kind in ("project_gltf", "project_file"), "Only project_file and project_gltf take source_hash.")
                if kind == "project_file":
                    pass
                elif kind in ("project_glb", "project_gltf"):
                    check("file" in args and "sha256" in args, f"Require file and sha256 for {kind}.")
                    path = resource(root, "imports/"+args["file"], "." + kind[8:])
                    if kind == "project_gltf":
                        regular(path, 8 << 20)
                        imported = path  # The offline worker hashes the exact bytes it reads.
                    else:
                        imported = read(path, 32 << 20)
                        check(hashlib.sha256(imported).hexdigest() == args["sha256"], "Imported GLB changed.")
                else:
                    check(not {"file", "sha256", "slot"} & args.keys(), "Only project_file, project_glb and project_gltf accept file, sha256 and slot.")
            elif name == "project_animation" and ("file" in args or "sha256" in args):
                check(not {"pin", "retarget", "layer", "pose_tick"} & args.keys(), "Send a rig plan separately from a file import.")
                check("file" in args, "Give file, a name in imports/. sha256 pins it.")
                _, imported = intake_module().ready(root, current, {"asset": "project_file", "file": args["file"]})
            # Fail before an expensive render if the publication location is
            # linked. Revalidate inside the final write lock as well.
            if not readonly and not args.get("dry_run"):
                output = root / {"project_export": "builds", "project_baseline": ".mcp-baselines"}.get(
                    name, ".mcp-history")
                if os.path.lexists(output):
                    directory(output)
                if name in MODEL_TOOLS and os.path.lexists(root / "models"):
                    directory(root / "models")
            if name in ("project_compare", "project_merge"):
                baseline = thaw(current, args["baseline"])
            current.stage(stage)
            staged = Project(stage).open(current.level)
            if name == "project_revert":
                guarded = restore(current, staged, args["snapshot"])
        camera = args
        if name == "project_baseline":
            camera = {"shot": "hero" if "focus_id" in args else "vista",
                      **{k: args[k] for k in CAMERA if k in args}}
        elif name == "project_compare":
            camera = baseline[2]
        elif name == "project_merge":
            extra, operations = rebase(current, staged, baseline, operations)
        if "operations" in args:
            extra.update(world_module().apply(staged, operations, args.get("large_world", False),
                                              lambda file: read(resource(root, "imports/" + file, ".png"), 32 << 20)))
            game_module().check_soils(staged, operations)
        elif name == "project_add_asset":
            extra = add_asset(sdk, staged, args, imported)
        elif name == "project_model":
            extra = game_module().add_models(staged, args["models"])
        elif name == "project_character":
            extra, made = game_module().add_character(staged, args)
        elif name == "project_generate":
            extra = {**report, **game_module().add_generated(sdk, staged, args, made)}
        elif name == "project_animation":
            extra = game_module().bind_animation(sdk, staged, args, imported and intake_module().movements(imported, args))
        elif name == "project_make_game":
            game_module().make_game(staged)
        elif name == "project_level":
            extra = level_module().change(sdk, root, staged, args)
        elif name == "project_sound":
            extra = sound_module().change(sdk, root, staged, args)
        elif configure:
            web_export.configure(staged, settings)
        elif name == "project_audit_site" and staged.doc.get("world") != "grid":
            # Convert older layouts to the Survey interchange format in the private copy only.
            staged.path.write_bytes(staged.scene.encode())
        candidate = Project(stage)
        if len(candidate.levels) >= current.level:
            candidate.open(current.level)
        if "prefabs" in candidate.doc and (not readonly or "operations" in args):
            prefab_module().guard(sdk, current, candidate)
        if candidate.meta != current.meta or name in MODEL_TOOLS:
            world_module().measure(candidate)
            candidate.reload()
        # The players and the test player see this level as a game of its own.
        alone = candidate.single() if several and name in LEVEL_ALONE and "level" in args else candidate
        if name == "project_audit_site":
            if candidate.doc.get("world") == "grid":
                extra.update(site_module().audit(sdk, candidate.single() if several else candidate, args, Path(tmp)), proposed="operations" in args)
            else:
                check("id" in args and not {"near", "through"} & args.keys(), "On an island give id. near and through are for scenes on the grid.")
                extra.update(audit_site(sdk, candidate, args))
            with lock(root):
                Project(root).expect(current.revision)
            return {"project": root.name, "revision": current.revision, **extra}, None
        if name == "project_check":
            if candidate.doc.get("play") != "game" and world_module().exists(candidate):
                with lock(root):
                    Project(root).expect(current.revision)
                return {"project": root.name, "revision": current.revision, **world_module().check_alone(candidate), "proposed": "operations" in args}, None
            found = game_module().findings(sdk, candidate, Path(tmp))
            for kind, rows in sound_module().findings(root, candidate, sdk).items():
                found[kind] += rows
            found["issues"] += world_module().problems(candidate)
            found["warnings"] += world_module().advice(candidate)
            for kind, rows in (*code_module().findings(sdk, candidate).items(), *font_module().findings(candidate.root, candidate.doc).items()):
                found[kind] += rows
            for n, (_, _, scene) in enumerate(candidate.levels, 1):
                parts = (scene.game.describe() if scene.game else {}).get("systems", {})
                if (parts.get("room") or {}).get("water") and not parts.get("water"):
                    found["warnings"].append({**({"level": n} if several else {}), "code": "room",
                                              "message": "The room has the sound of water, and the scene has no water. It stays silent. Add a stream or a basin, or set water of room to 0."})
            seconds = None if several else current.tested().get("playtest", {}).get("seconds")
            for n, (_, _, scene) in enumerate(candidate.levels, 1):
                late = game_module().no_checkpoint(scene, seconds, several)
                if late:
                    found["warnings"].append({**({"level": n} if several else {}), **late})
            if "level" in args and several:
                # Checked together with the others, because an earlier level can give the player an ability.
                found = {k: [i for i in rows if i.get("level", args["level"]) == args["level"]] for k, rows in found.items()}
                extra["level"] = args["level"]
            extra.update(ok=not found["issues"], **found, proposed="operations" in args)
            extra["counts"] = [{"level": n, "name": row[0], **candidate.at(n).counts()} for n, row in enumerate(candidate.levels, 1)] \
                if several and "level" not in args else candidate.counts()
            with lock(root):
                extra.update(Project(root).expect(current.revision).tested() if "operations" not in args else {})
            return {"project": root.name, "revision": current.revision, **extra}, None
        if candidate.doc.get("play") == "game" and name == "project_playtest":
            whole = several and "level" not in args
            data = (level_module() if whole else game_module()).playtest(sdk, alone, args, Path(tmp))
            if several and not whole:
                data = {"level": args["level"], "alone": ALONE, **data}
            # The project remembers how the whole game went.
            keep = "operations" not in args and (whole or not several)
            with lock(root, keep):
                saved = Project(root).expect(current.revision)
                if keep:
                    saved.remember(data)
            return {"project": root.name, "revision": current.revision, "proposed": "operations" in args, **data}, None
        check(name != "project_playtest" or not {"styles", "seeds", "seed", "seconds"} & args.keys(),
              "Styles, seeds and seconds apply to games only.")
        # Serialize offscreen GPU launches per library. Leave the project lock
        # free during rendering, then compare the original revision once more.
        with lock(library, True):
            if browser or name == "project_export":
                built = Path(tmp) / "exported.player"
                if game:
                    sound_module().bring(root, candidate)
                if game and browser:
                    built.mkdir()
                    fmt = args.get("format") or ("folder" if world_module().in_game(candidate) else "html")
                    extra = game_module().export_browser(sdk, candidate, built, fmt, Path(tmp), library, args.get("replay"),
                                                         backend=args.get("backend", "webgl2"), gpu_effects=args.get("gpu_effects", False),
                                                         gpu_contacts=args.get("gpu_contacts", False),
                                                         gpu_cull=args.get("gpu_cull", False), gpu_light=args.get("gpu_light", True), shadow_lamp=args.get("shadow_lamp"),
                                                         weather_transition=args.get("weather_transition"), model_mb=args.get("model_mb"))
                elif game:
                    # What project_replay showed is what ships, unless the call names a host.
                    host = args.get("host") or (game_module().replay_player(sdk) if candidate.doc.get("world") == "grid" else "c")
                    opts = {k: args[k] for k in ("shadow_lamp", "weather_transition") if k in args}
                    binary, extra = game_module().export_native(sdk, candidate, built, Path(tmp), library, host, args.get("replay"), **opts)
                    extra["host"] = host
                elif world_module().exists(candidate):
                    check("replay" not in args, "This world has no gameplay replay. Omit replay.")
                    check(browser, "A large world has no desktop export yet. Choose target=browser with format=folder.")
                    extra = world_module().export(sdk, candidate, built, args.get("format"))
                elif browser:
                    built.mkdir()
                    package = web_export.build(sdk, candidate, built/"index.html", args.get("web"), music,
                                               output_format=args.get("format"), character_bytes=character, replay=args.get("replay"))
                    image = None
                    if preview:
                        if __package__:
                            from . import web_inspect
                        else:
                            import web_inspect
                        frame, image = web_inspect.capture(sdk, built, args)
                        extra.update(package=package, preview=frame, proposed="operations" in args)
                    else:
                        extra = package
                else:
                    binary = export(sdk, candidate, built)
            elif name == "project_replay":
                info, image = game_module().replay(sdk, alone, args, Path(tmp), sound_root=root)
                extra.update(info, proposed="operations" in args, **({"level": args["level"], "alone": ALONE} if several and "level" in args else {}))
            elif name == "project_model_preview":
                info, image = game_module().preview_models(sdk, candidate, args, Path(tmp))
                extra.update(info)
            elif name == "project_character" and made and args.get("include_image"):
                image = game_module().show(sdk, made, extra["height"], Path(tmp))
            elif name == "project_generate" and args.get("include_image"):
                image = game_module().show_generated(sdk, made, extra, Path(tmp))
            elif name == "project_animation" and "pose_tick" in args:
                image = game_module().rig_picture(extra["rig"], extra.get("pin", {}).get("contacts", []))
            elif name in MODEL_TOOLS and name != "project_add_asset":
                image = None  # project_model_preview shows it. A new binding alone changes no pixel.
            elif name == "project_profile":
                extra.update(profile(sdk, candidate, args))
                image = None
            elif name == "project_playtest":
                result, image = playtest(sdk, candidate)
                extra.update(result, proposed="operations" in args)
            else:
                shown = args.get("include_image") or name == "project_preview"
                if name == "project_preview" and candidate.doc.get("play") == "game" and code_module().state(candidate.root):
                    extra["note"] = "This is the scene before the code in game/ runs. project_replay shows the game with it."
                # A large world has its own view. The scene is still opened when it changed.
                beside = world_module().exists(candidate) and candidate.doc.get("play") != "game"
                image = None if beside and candidate.raw == current.raw and candidate.meta == current.meta else \
                    render(sdk, candidate, {k: v for k, v in camera.items() if k != "focus_id"} if beside else camera,
                           extra if shown and camera is args else None)
                if beside and shown:
                    image = world_module().picture(sdk, candidate, camera, [camera["focus_id"]] if "focus_id" in camera else
                                                   (extra.get("added_ids") or world_module().touched(operations or ()))[:64])
        if name == "project_baseline":
            token, frozen = freeze(candidate, current.revision, camera, image)
        elif name == "project_compare":
            metrics, image = compare(candidate, baseline, args, image)
            extra.update(metrics)
        with lock(root, not readonly and not args.get("dry_run")):
            original = Project(root)
            # Another author can finish this same request while we render.
            if request and (repeat := request.lookup(original)):
                return repeat, None
            original.expect(current.revision).open(current.level)
            if name == "project_revert" and guarded is not None:
                recheck_restore(original, args["snapshot"], guarded)
            if name in ("project_revert", "project_level"):
                level_module().recheck_added(original, candidate, name == "project_revert" or "scene" in args)
                if levels(original.doc) != levels(candidate.doc):
                    level_module().check_space(root / ".mcp-history")
            if name == "project_baseline":
                folder = root / ".mcp-baselines"
                folder.mkdir(exist_ok=True, mode=0o700)
                storage(folder, available=True)
                publish(frozen, directory(folder) / token)
                return {"project": root.name, "revision": original.revision, "camera": camera,
                        "baseline": token}, image if args.get("include_image", True) else None
            if name == "project_export":
                builds = root / "builds"
                builds.mkdir(exist_ok=True)
                out = directory(builds) / f"player-{secrets.token_hex(8)}"
                check(not os.path.lexists(out), "Output already exists.")
                publish(built, out)
                if game:
                    extra["saving"] = SAVING + (" It also saves at the start of every level." if several else "")
                if browser:
                    return {"revision": original.revision, **extra,
                            "player": (out / "index.html").relative_to(library).as_posix()}, None
                return {"revision": original.revision, **extra,
                        "player": (out / "bin" / binary).relative_to(library).as_posix()}, None
            if readonly:
                return {"project": root.name, "revision": original.revision, **({"level": current.level} if several and name != "project_export" else {}),
                        **extra}, image
            if args.get("dry_run"):
                result = {**candidate.since(original), "revision": original.revision, "dry_run": True}
            elif name == "project_merge" and candidate.raw == original.raw:
                result = {**original.since(original), "unchanged": True}
            else:
                if name == "project_revert" and (moved := world_module().changed(original, candidate)):
                    extra["world"] = {"squares_changed": sum(moved.values())}
                token = commit(original, candidate, name in MODEL_TOOLS, None, request)
                saved = Project(root)
                result = {**saved.open(min(current.level, len(saved.levels))).since(original), "snapshot": token}
                if request:
                    result.update(request_id=request.key, repeated=False, base_revision=request.base)
                    try:
                        request.finish(result, extra.get("added_ids", []))
                    except (OSError, ValueError):
                        # The commit is already durable. Return its real outcome.
                        result["warning"] = "Saved but the retry receipt could not be confirmed. Inspect this revision before further edits."
                if name == "project_generate":
                    generators().forget(args["job"])
            if moved := extra.pop("moved", None):
                # They are still there, only not in the scene.
                result["changes"] = {k: v for k, v in result["changes"].items() if k != "removed"}
                if gone := [i for i in result["changes"].get("removed", ()) if i not in moved]:
                    result["changes"]["removed"] = gone
            if room:
                undo = [result["snapshot"], *room.pop("undo")] if "undo" in room else None
                result.update(room, **({"undo": undo, "undo_next": "To undo, call project_revert with each snapshot in undo, in this order."} if undo else {}))
            if name == "project_level" or (name == "project_revert" and levels(original.doc) != levels(candidate.doc)):
                if name == "project_level":
                    result = {k: v for k, v in result.items() if k not in ("changes", "counts", "next_id")}
                listed = candidate if args.get("dry_run") else saved
                result["levels"] = level_module().listing(listed)
            if name == "project_sound":
                result = {k: v for k, v in result.items() if k not in ("changes", "counts", "next_id")}
                listed = candidate if args.get("dry_run") else saved
                result["list"] = [f"{row['id']} {row['name']}, {row['kind']}, volume {row['volume']}" for row in listed.sounds]
                result.update({"cues": listed.cues} if listed.cues else {})
            show = args.get("include_image") or (name == "project_animation" and "pose_tick" in args)
            return {**result, **extra}, image if show else None
