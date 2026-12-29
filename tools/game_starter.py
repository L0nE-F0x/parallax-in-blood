"""The working game that every new game project starts from.

It is small on purpose: a hero, three gems, one patrolling drone and a goal. It
passes bin/play check as written, so an author always edits a game that runs.
"""
from functools import cache

if __package__:
    from . import character, model_kit
else:
    import character
    import model_kit

MODELS = (
    # A description for tools/character.py. All others are parts for the model kit.
    ("Hero", {"kind": "humanoid", "name": "Hero", "mood": "cheerful", "accessories": ["backpack"],
              "colors": {"outfit": "#2f7de1", "accent": "#ff8a3d"}}),
    ("Gem", [
        {"shape": "cone", "size": [0.6, 0.4, 0.6], "at": [0, 0.6, 0], "segments": 6, "color": "#35e0d0",
         "roughness": 0.2, "glow": 0.35},
        {"shape": "cone", "size": [0.6, 0.4, 0.6], "at": [0, 0.2, 0], "rotate": [180, 0, 0], "segments": 6,
         "color": "#1fb8c9", "roughness": 0.2, "glow": 0.35}]),
    ("Goal", [
        {"shape": "cylinder", "size": [1.4, 0.16, 1.4], "at": [0, 0.08, 0], "bevel": 0.05, "color": "#e8eef5"},
        {"shape": "torus", "size": [1.2, 0.1, 1.2], "at": [0, 0.18, 0], "color": "#ffc933", "glow": 0.6},
        {"shape": "cylinder", "size": [0.08, 1.8, 0.08], "at": [0, 1.05, 0], "color": "#cdd6e0", "metallic": 0.8,
         "roughness": 0.3},
        {"shape": "polygon", "size": [0.8, 0.5, 0.06], "at": [0.42, 1.68, 0], "points": [[0, 0], [1, 0.5], [0, 1]],
         "color": "#ff5a5f"}]),
    ("Drone", [
        {"shape": "sphere", "size": [0.9, 0.7, 0.9], "at": [0, 0.6, 0], "color": "#d8343f", "roughness": 0.35},
        {"shape": "torus", "size": [1.15, 0.14, 1.15], "at": [0, 0.58, 0], "color": "#2a2f3a", "metallic": 0.7,
         "roughness": 0.35},
        {"shape": "sphere", "size": [0.34, 0.3, 0.16], "at": [0, 0.68, 0.39], "color": "#fff3c4", "glow": 0.9},
        {"shape": "cone", "size": [0.16, 0.34, 0.16], "at": [0.3, 1.0, 0], "rotate": [0, 0, -30],
         "color": "#2a2f3a", "mirror": "x"}]),
    ("Block", [
        {"shape": "rounded_box", "size": [1, 1, 1], "at": [0, 0.5, 0], "bevel": 0.07, "color": "#8d9db3",
         "roughness": 0.75}]),
    ("Spikes", [
        {"shape": "cylinder", "size": [1.1, 0.12, 1.1], "at": [0, 0.06, 0], "color": "#3b4252"},
        {"shape": "cone", "size": [0.22, 0.6, 0.22], "at": [0, 0.4, 0], "color": "#c9d3e0", "metallic": 0.7,
         "roughness": 0.3},
        {"shape": "cone", "size": [0.2, 0.5, 0.2], "at": [0.34, 0.35, 0], "color": "#c9d3e0", "metallic": 0.7,
         "roughness": 0.3, "around": 6}]),
)


@cache
def built():
    """Name to GLB and the placement that shows it at its size. The hero takes about a second."""
    models = {}
    for name, spec in MODELS:
        if isinstance(spec, dict):
            data, report = character.make_character(**spec)
            models[name] = data, model_kit.placement(2 * report["height"])
        else:
            data, report = model_kit.package(name, spec)
            models[name] = data, report["place"]
    return models


def operations(title):
    """The scene as the same typed edits an author sends."""
    size = {name: place for name, (_, place) in built().items()}
    slot = {name: i for i, (name, _) in enumerate(MODELS)}
    ops = []

    def put(model, name, x, z, yaw=0, **component):
        ops.append({"op": "add", "slot": slot[model], "name": name, "x": x, "z": z, "yaw": yaw,
                    "height": size[model]["height"]})
        ops.append({"op": "component", "id": -sum(op["op"] == "add" for op in ops), "scale": size[model]["scale"],
                    **component})
    put("Hero", "Hero", 0, 8, 180, role="player")
    for i, (x, z) in enumerate(((-6, 3), (6, 0), (-5, -5)), 1):
        put("Gem", f"Gem {i}", x, z, role="pickup", motion="bob", value=10, lift=3)
    put("Drone", "Drone", -4, -1, 90, role="hazard", motion="patrol", range=80, speed=30, angle=90, value=1, lift=2)
    put("Goal", "Goal", 0, -9, role="goal")
    ops.append({"op": "game", "win": ["collect", "goal"], "bound_x": 120, "bound_z": 120, "camera": "follow",
                "camera_height": 125, "camera_distance": 95, "ground_style": "tiles", "music": "calm"})
    for index, text in enumerate((title, "Collect the gems, then reach the flag", "Watch the drone and time your run",
                                  "You did it!", "Out of hearts. Try again!")):
        ops.append({"op": "text", "index": index, "value": text})
    return ops


def write_models(folder, models=None):
    """Write only inside the SDK's fresh staging area before atomic publication."""
    for name, (data, _) in (models or built()).items():
        path = folder / (name.lower() + ".glb")
        with path.open("xb") as target:
            target.write(data)
        yield "models/" + path.name


def scene(title, ops=None, slots=len(MODELS)):
    """A v6 scene. Its defaults come from the installed runtime, so bin/play must be present."""
    if __package__:
        from . import project_mcp as pm
    else:
        import project_mcp as pm
    reason = pm.connect(pm.game_scene.SDK)
    pm.check(reason is None, reason)
    ops = ops or operations(title)
    # One by one, because a finished game needs more edits than one call may carry.
    for op in ops:
        pm.validate({"operations": [op]}, pm.obj({"operations": pm.OPERATIONS}, "operations"))
    blank = [{k: -1 for k in pm.MATERIAL} for _ in range(pm.game_scene.SLOTS)]
    result = pm.Scene({"exposure": 0, "sun": 6, "cover": 0}, blank, [], 1)
    result.apply(ops, slots)
    return result.encode()
