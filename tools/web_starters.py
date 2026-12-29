"""Populate an unpublished blank grid with one of the reviewed browser starters."""
import hashlib
import json
import shutil


def populate(sdk, root, sample):
    # Keep game logic editable in its own package. The native grid and MCP
    # preview only consume the scene. No compilation happens when opening it.
    if __package__:
        from . import project_mcp as pm, web_export
    else:
        import project_mcp as pm
        import web_export
    base = sdk / "browser"
    rules = base / "guest"
    board = json.loads((rules / (sample+".json")).read_bytes())
    (root / "rules").mkdir()
    for path in sorted((rules / sample).glob("*.blood")):
        shutil.copyfile(path, root / "rules" / path.name)
    settings = dict(backend="auto")
    if sample == "vale":
        names = {}
        files = ("fox-idle.glb",)
        slots = {"player":5, "shrine":1, "firefly":4, "rock":0, "wisp":2}
        settings.update(mode="vale", actors=[dict(id=o["id"],kind=o["kind"]) for o in board])
    else:
        settings.update(mode="guest",module=hashlib.sha256((rules / (sample+".wasm")).read_bytes()).hexdigest())
        if sample == "relay":
            names = {1:"Paddle",3:"Orb"}
            slots = {1:5,3:6}
            files = ("paddle.glb","orb.glb")
            settings.update(title="Pulse Relay",goal="Return the orb three times",dash="Sprint",
                            hint="A / D    Move     |     Space    Sprint",
                            instructions="Catch the golden orb on your paddle. Return it three times to win. "
                            "One miss ends the round. Move with A and D or the arrows. Hold Space to sprint.",
                            models=[dict(kind=1,slot=5,glow=35),dict(kind=3,slot=6,glow=60)])
        elif sample == "keeper":
            names = {1:"Fox",3:"Star"}
            slots = {1:7,3:5}
            files = ("star.glb","meridian.glb","fox-idle.glb")
            fox = (base / "skin/keeper.glb").read_bytes()
            pin = hashlib.sha256(fox).hexdigest()
            (root / "imports").mkdir()
            (root / "imports" / (pin+".glb")).write_bytes(fox)
            settings.update(stage="scene",camera=dict(height=22,distance=10),title="Star Keeper",goal="Catch six falling stars",dash="Dash",
                            hint="WASD    Move     |     Space    Dash",
                            instructions="Run to the gold rings. Catch six stars before three land. Go for the lowest first. "
                            "Move with WASD or the arrows. Press Space while moving to dash for extra points.",
                            character=dict(id=1,sha256=pin,clips={k:k for k in ("idle","move","dash","hurt","cheer")}),
                            models=[dict(kind=1,slot=7,glow=22),dict(kind=3,slot=5,glow=55),dict(kind=0,slot=6,glow=21)])
        else:
            raise ValueError("Unknown browser starter")
    metadata = json.loads((root/"parallax.json").read_bytes())
    for index,name in enumerate(files,5):
        relative = "models/"+name
        shutil.copyfile(base/"samples"/name, root/relative)
        metadata["asset"+str(index)] = relative
    (root/"parallax.json").write_text(json.dumps(metadata,indent=2,sort_keys=True)+"\n",encoding="utf8")
    project = pm.Project(root)
    ops = []
    for item in board:
        kind = item["kind"]
        label = names.get(kind,str(kind).title())+" "+str(item["id"])
        tall = kind in ("shrine","player") or sample == "keeper" and kind == 1
        ops.append(dict(op="add", slot=slots[kind], height=2 if tall else 1, yaw=0,
                        x=item["x"], z=item["z"], name=label, group="Cast"))
    pm.check(project.scene.apply(ops,len(project.slots)) == [o["id"] for o in board], "Invalid starter IDs.")
    if sample == "keeper":
        project.scene.apply([dict(op="add",slot=6,x=0,z=0,height=5,yaw=0,name="Meridian",group="Scenery")],
                            len(project.slots))
    project.path.write_bytes(project.scene.encode())
    pm.validate(settings,pm.WEB_SETTINGS)
    web_export.configure(project,settings)
    pm.Project(root)
