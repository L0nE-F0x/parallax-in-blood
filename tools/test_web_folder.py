"""Static folder and trusted guest export checks. All projects are disposable private grids."""
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

if __package__:
    from . import test_web_export as fixtures
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_web_export as fixtures


SDK = fixtures.SDK
GUEST = SDK / "browser/guest"


def digest(data):
    return hashlib.sha256(data).hexdigest()


@unittest.skipUnless(os.name == "posix", "Requires POSIX directory locking")
class BrowserFolder(unittest.TestCase):
    # Reuse the private project and MCP fixture without rerunning its tests.
    setUp = fixtures.BrowserExport.setUp
    call = fixtures.BrowserExport.call

    def cli(self, output, *options, error=False):
        cmd = [sys.executable, "-I", "-B", SDK / "tools/px.py", "web", self.root,
               "--out", output, *options]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=50)
        if error:
            self.assertNotEqual(result.returncode, 0, result.stdout)
            return result.stderr + result.stdout
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def folder(self, report):
        self.assertEqual(report["format"], "folder")
        entry = self.library / report["player"]
        root = entry.parent
        raw = (root / "parallax-web.json").read_bytes()
        manifest = json.loads(raw)
        self.assertEqual(manifest["schema"], 1)
        self.assertEqual(manifest["entry"], "index.html")
        self.assertEqual(entry, root / manifest["entry"])
        self.assertEqual(report["manifest_sha256"], digest(raw))
        self.assertEqual(report["sha256"], digest(entry.read_bytes()))
        files = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
        self.assertEqual(files, set(manifest["files"]) | {"parallax-web.json"})
        self.assertEqual(report["files"], len(files))
        total = len(raw)
        for name, metadata in manifest["files"].items():
            data = (root / name).read_bytes()
            total += len(data)
            self.assertEqual(metadata, dict(size=len(data), sha256=digest(data)), name)
            if name.startswith("assets/"):
                self.assertEqual(Path(name).stem, digest(data))
            # CSS paths resolve from the stylesheet, ESM paths from the importer.
            if name.endswith(".css"):
                for asset in re.findall(r"""url\(['"]?([^'")]+)""", data.decode()):
                    if not asset.startswith("data:"):
                        self.assertIn((Path(name).parent / asset).as_posix(), files)
            if name.endswith(".js"):
                for ref in re.findall(r"""(?:\bfrom\s*|import\()['"](\.{1,2}/[^'"]+\.js)['"]""", data.decode()):
                    path = (root / name).parent / ref
                    self.assertIn(path.resolve().relative_to(root).as_posix(), files)
        self.assertEqual(report["size"], total)
        self.assertTrue(any(name.startswith("runtime/") for name in files))
        return json.loads((root / manifest["scene"]).read_bytes())

    def place(self, rows, slots=False):
        header = f"PARALLAX 5\n0 3 8 {max(row['id'] for row in rows)+1}" + " -1 -1"*8
        items = [f"{r['x']} {r['z']} 1 90 {r['kind']-1 if slots else 0} {r['id']} Label -"
                 for r in rows]
        self.scene.write_text("\n".join([header, *items, ""]), encoding="ascii")
        self.rev = self.call("inspect")["revision"]

    def test_cli_content_addresses_deduplicate_and_preserve_existing_paths(self):
        (self.root / "models/wall.glb").write_bytes(self.cube.read_bytes())
        self.scene.write_bytes(self.scene.read_bytes().replace(b"0 0 2 Coin", b"0 1 2 Coin"))
        out = self.tmp / "web build"
        report = self.cli(out, "--format", "folder")
        data = self.folder(report)
        model = "assets/" + digest(self.cube.read_bytes()) + ".glb"
        self.assertEqual([asset["uri"] for asset in data["assets"]], [model, model])
        self.assertEqual(list(out.rglob("*.glb")), [out / model])
        again = self.cli(self.tmp / "repeat", "--format", "folder")
        self.assertEqual(again["manifest_sha256"], report["manifest_sha256"])
        marker = out / "keep"
        marker.write_text("private")
        self.cli(out, "--format", "folder", error=True)
        self.assertEqual(marker.read_text(), "private")
        link = self.tmp / "dangling"
        link.symlink_to(self.tmp / "missing")
        self.cli(link, "--format", "folder", error=True)
        self.assertTrue(link.is_symlink())
        standalone = self.tmp / "offline.html"
        self.cli(standalone, "--format", "html")
        payload = fixtures.payload(standalone.read_bytes())
        self.assertEqual(payload["instances"], data["instances"])
        self.assertTrue(payload["assets"][0]["uri"].startswith("data:model/gltf-binary;base64,"))

    def test_saved_format_and_single_export_overrides(self):
        settings = dict(fixtures.GALLERY, format="folder", backend="webgl2")
        saved = self.call("web", web=settings)
        self.rev = saved["revision"]
        self.assertEqual(saved["changes"], {"browser": [None, settings]})
        report = self.call("export", target="browser")
        data = self.folder(report)
        self.assertEqual(data["instances"][1]["tint"], fixtures.TINT["color"])
        self.assertEqual(data["backend"], "webgl2")
        html = self.call("export", target="browser", format="html")
        entry = self.library / html["player"]
        self.assertFalse((entry.parent / "parallax-web.json").exists())
        self.assertEqual(fixtures.payload(entry.read_bytes())["instances"], data["instances"])
        cli = self.cli(self.tmp / "offline.html", "--format", "html")
        self.assertEqual(cli["sha256"], html["sha256"])
        result = self.cli(self.tmp / "default")
        self.assertEqual(result["manifest_sha256"], report["manifest_sha256"])
        self.assertEqual(self.call("inspect")["browser"], settings)
        self.assertEqual(self.call("inspect")["revision"], self.rev)
        with patch.object(fixtures.project, "export") as native:
            self.call("export", target="native", format="folder", error=True)
            native.assert_not_called()
        self.call("export", target="browser", format="zip", error=True)

    def test_runner_folder_includes_runtime_and_preflight(self):
        report = self.call("export", target="browser", web=fixtures.RUNNER, format="folder")
        data = self.folder(report)
        base = (self.library / report["player"]).parent
        self.assertEqual((base / data["wasm"]).read_bytes(), (SDK / "browser/runner/runner.wasm").read_bytes())
        self.assertEqual(report["pilot"]["ticks"], 14400)
        self.assertEqual(len(list(base.rglob("*.woff2"))), 3)
        self.assertNotIn("browser", self.call("inspect"))

    def test_vale_actor_ids_and_pilot(self):
        rows = [dict(item, id=item["id"] + 100) for item in json.loads((GUEST / "vale.json").read_text())]
        self.place(rows)
        actors = [dict(id=r["id"], kind=r["kind"]) for r in reversed(rows)]
        saved = self.call("web", web=dict(mode="vale", actors=actors))
        self.rev = saved["revision"]
        report = self.call("export", target="browser", format="folder")
        data = self.folder(report)
        self.assertEqual(data["mode"], "vale")
        self.assertEqual([obj["kind"] for obj in data["instances"]], [r["kind"] for r in rows])
        self.assertEqual(report["pilot"]["collected"], 5)
        self.assertGreater(report["pilot"]["health"], 0)
        self.assertEqual(report["pilot"], saved["pilot"])
        root = (self.library / report["player"]).parent
        self.assertEqual((root / data["wasm"]).read_bytes(), (GUEST / "vale.wasm").read_bytes())
        self.assertEqual((root / data["hero"]).read_bytes(), (SDK / "browser/skin/fox.glb").read_bytes())

    def test_invalid_vale_bindings_never_publish(self):
        rows = json.loads((GUEST / "vale.json").read_text())
        self.place(rows)
        actors = [dict(id=r["id"], kind=r["kind"]) for r in rows]
        for bindings in (actors[:-1], [actors[1], *actors[1:]],
                         [dict(id=999, kind="player"), *actors[1:]],
                         [dict(id=1, kind="unknown"), *actors[1:]],
                         [dict(id=1, kind="shrine"), *actors[1:]]):
            with self.subTest(bindings=bindings[0]):
                web = dict(mode="vale", actors=bindings)
                self.call("web", web=web, error=True)
                self.call("export", target="browser", web=web, format="folder", error=True)
        self.call("web", web=dict(mode="gallery", actors=actors), error=True)
        self.call("web", web=dict(mode="vale", actors=actors, tints=[fixtures.TINT]), error=True)
        self.assertEqual(self.meta.read_bytes(), self.original)
        self.assertFalse((self.root / "builds").exists())

    def test_starter_games_and_local_rules_override(self):
        for sample in ("relay","vale","keeper"):
            self.root = self.tmp / sample
            subprocess.run([sys.executable, "-I", "-B", SDK/"tools/px.py", "new", self.root,
                            "--template", sample], check=True, timeout=30)
            self.assertEqual((self.root/"rules/game.blood").read_bytes(), (GUEST/sample/"game.blood").read_bytes())
            if sample in ("vale","keeper"):
                start=fixtures.project.Project(self.root)
                slot=start.scene.instances[0]["slot"]
                self.assertEqual(list(start.models())[slot].name,"fox-idle.glb")
            default = self.cli(self.tmp / (sample+".html"))
            self.assertEqual(default["mode"], "vale" if sample=="vale" else "custom")
        before = (self.root/"parallax.json").read_bytes()
        override = self.tmp / "variant.html"
        self.assertIn("--trust-source", self.cli(override, "--build-rules", error=True))
        self.assertFalse(override.exists())
        game = self.root/"rules/game.blood"
        old = game.read_text()
        game.write_text(old.replace("s.health = 3","s.health = 4"))
        self.assertNotEqual(old,game.read_text())
        rebuilt = self.cli(override,"--build-rules","--trust-source")
        self.assertEqual(rebuilt["local_override"],"rules")
        self.assertNotEqual(rebuilt["module"],default["module"])
        self.assertEqual((self.root/"parallax.json").read_bytes(),before)
        self.assertEqual(self.cli(self.tmp/"saved.html")["sha256"], default["sha256"])

    def test_keeper_textured_rig_and_static_proxy(self):
        self.root = self.tmp / "Keeper"
        subprocess.run([sys.executable, "-I", "-B", SDK/"tools/px.py", "new", self.root,
                        "--template", "keeper"], check=True, timeout=30)
        native = self.root / "models/fox-idle.glb"
        original = native.read_bytes()
        out = self.tmp / "keeper-web"
        report = self.cli(out, "--format", "folder")
        scene = self.folder(report)
        asset = lambda data: next(a["uri"] for a in data["assets"] if a["kind"] == 1)
        proxy = (out / asset(scene)).read_bytes()
        self.assertEqual((out / scene["hero"]).read_bytes(), (SDK / "browser/skin/keeper.glb").read_bytes())
        self.assertEqual(report["primitives"], 8)  # Three static meshes + five skinned primitives.
        self.assertEqual(native.read_bytes(), original)

        def split(data):
            length = int.from_bytes(data[12:16], "little")
            return json.loads(data[20:20+length]), data[28+length:]

        doc, before = split(original)
        compact, after = split(proxy)
        index = doc["asset"]["extras"]["poseView"]
        pose = doc["bufferViews"][index]
        self.assertEqual(compact["bufferViews"], doc["bufferViews"][:-1])
        self.assertNotIn("extras", compact["asset"])
        self.assertEqual(after, before[:pose["byteOffset"]])
        self.assertEqual(before[len(after):len(after)+4], b"PXP1")
        saved = self.tmp / "keeper.html"
        self.cli(saved)
        data = fixtures.payload(saved.read_bytes())
        self.assertEqual(base64.b64decode(asset(data).split(",", 1)[1]), proxy)
        # A self-declared generator or even a one-byte change is not enough
        # to opt a project asset into SDK-only stripping.
        edited = original[:-1] + bytes([original[-1] ^ 1])
        native.write_bytes(edited)
        again = self.tmp / "edited.html"
        self.cli(again)
        self.assertEqual(base64.b64decode(asset(fixtures.payload(again.read_bytes())).split(",", 1)[1]), edited)

    def relay_scene(self):
        # Use default two proxy slots and remap the second one to guest kind 3.
        rows = json.loads((GUEST / "relay.json").read_text())
        rows[1]["kind"] = 2
        self.place(rows, slots=True)
        return dict(mode="guest", module=digest((GUEST / "relay.wasm").read_bytes()),
                    models=[dict(kind=1, slot=0), dict(kind=3, slot=1, glow=50)])

    def test_reviewed_guest_binds_by_kind_and_checks_imports(self):
        settings = self.relay_scene()
        settings.update(title="Pulse Relay", goal="Return the orb", dash="Sprint", backend="webgpu")
        settings["instructions"] = "Literal </script> & text"
        for invalid in [dict(module="../no"),dict(module="1"*64),dict(actors=[]),
                        dict(mode="gallery"),dict(dash="bad control"),
                        dict(models=[dict(kind=1,slot=0)]),
                        dict(models=[dict(kind=1,slot=0),dict(kind=1,slot=1)]),
                        dict(models=[dict(kind=1,slot=0),dict(kind=3,slot=0)]),
                        dict(models=[dict(kind=1,slot=0),dict(kind=3,slot=8)])]:
            self.call("web", web={**settings, **invalid}, error=True)
        self.assertEqual(self.meta.read_bytes(), self.original)
        saved = self.call("web", web=settings)
        self.rev = saved["revision"]
        self.assertEqual(self.call("inspect")["browser"],settings)
        report = self.call("export", target="browser")
        raw = (self.library / report["player"]).read_bytes()
        self.assertNotIn(b"Literal </script>", raw)
        data = fixtures.payload(raw)
        self.assertEqual(data["presentation"]["instructions"],settings["instructions"])
        self.assertEqual(data["backend"],"webgpu")
        self.assertEqual(data["assets"][1]["textureGlow"], .5)
        self.assertEqual([row["kind"] for row in data["instances"]],[1,3])
        self.assertEqual(report["startupTicks"],4)
        self.assertEqual(report["module"],settings["module"])

    def test_external_module_requires_operator_library_and_digest(self):
        settings = self.relay_scene()
        # Distinct valid module with a tiny custom section.
        reviewed = (GUEST / "relay.wasm").read_bytes() + b"\x00\x02\x01Q"
        pin = settings["module"] = digest(reviewed)
        path = self.tmp / (pin+".wasm")
        (self.root / path.name).write_bytes(reviewed)
        with patch.dict(os.environ, PARALLAX_GUEST_LIBRARY=""):
            self.call("web", web=settings, error=True)
        with patch.dict(os.environ, PARALLAX_GUEST_LIBRARY=str(self.tmp)):
            path.symlink_to(self.root / path.name)
            self.call("web", web=settings, error=True)
            path.unlink()
            path.write_bytes(b"wrong")
            self.call("web", web=settings, error=True)
            path.write_bytes(reviewed)
            report = self.call("export", target="browser", web=settings, format="folder")
            data = self.folder(report)
            self.assertEqual((self.library / report["player"]).parent.joinpath(data["wasm"]).read_bytes(), reviewed)

    def test_character_pin_and_clip_validation(self):
        rows = json.loads((GUEST/"keeper.json").read_text())
        self.place([dict(row,kind=min(2,row["kind"])) for row in rows], slots=True)
        module = digest((GUEST/"keeper.wasm").read_bytes())
        skin = (SDK/"browser/skin/fox.glb").read_bytes()
        pin = digest(skin)
        settings = dict(mode="guest",module=module,models=[dict(kind=1,slot=0),dict(kind=3,slot=1)],
                        character=dict(id=1,sha256=pin,clips=dict(idle="idle",move="move")))
        self.call("web", web=settings, error=True)
        path = self.root / "imports" / (pin+".glb")
        path.parent.mkdir()
        path.write_bytes(skin)
        for invalid in [dict(id=432),dict(clips={}),dict(clips=dict(idle="missing")),
                        dict(clips=dict(idle="idle",unknown="move"))]:
            web = dict(settings,character={**settings["character"],**invalid})
            self.call("web", web=web, error=True)
        self.rev = self.call("web", web=settings)["revision"]
        report = self.call("export",target="browser",format="folder")
        data = self.folder(report)
        self.assertEqual(data["character"],settings["character"])
        self.assertEqual(data["hero"],"assets/"+pin+".glb")
        self.assertEqual(report["models"],3)
        path.write_bytes(b"changed")
        self.call("export",target="browser",error=True)
        self.assertEqual(self.call("inspect")["revision"],self.rev)

    def test_guest_replay_checks_before_publish_and_stays_out_of_player(self):
        settings = self.relay_scene()
        miss = dict(steps=[dict(ticks=360)], status="lost")
        checks = self.call("web", web=settings, replay=miss, dry_run=True)
        self.assertEqual(checks["replay"]["status"],"lost")
        self.assertEqual(self.meta.read_bytes(), self.original)
        for bad in [dict(miss,status="won"), dict(miss,min_score=1),dict(steps=[]),
                    dict(steps=[dict(ticks=360,x=101)]), dict(steps=[dict(ticks=7200)]*11),
                    dict(steps=[dict(ticks=1,dash=1)])]:
            self.call("web", web=settings, replay=bad, error=True)
            self.call("export", target="browser", web=settings, replay=bad, error=True)
        self.assertFalse((self.root/"builds").exists())
        self.call("export", target="native", replay=miss, error=True)
        win = json.loads((GUEST/"relay-run.json").read_text())
        report = self.call("export", target="browser", web=settings, replay=win)
        self.assertEqual(report["replay"]["score"],450)
        self.assertEqual(report["replay"]["status"],"won")
        ordinary = self.call("export", target="browser", web=settings)
        self.assertEqual(report["sha256"],ordinary["sha256"])
        self.assertNotIn("replay", ordinary)

    def test_authored_scenery_and_camera_are_separate_from_game_state(self):
        settings=self.relay_scene()
        self.meta.write_text(json.dumps(dict(json.loads(self.original),asset2="models/pillar.glb")))
        self.scene.write_bytes(self.scene.read_bytes().replace(b"0 3 8 3",b"0 3 8 4")+
                               b"5 5 3 45 2 3 Marker Art\n")
        self.rev=self.call("inspect")["revision"]
        settings["models"].append(dict(slot=2,kind=0))
        settings.update(stage="scene",camera=dict(follow=1,height=11,distance=5))
        for camera in [dict(follow=3,height=10,distance=3),dict(distance=-1,height=11),dict(height=2)]:
            self.call("web", web=dict(settings,camera=camera),error=True)
        report = self.call("export", target="browser", web=settings,format="folder")
        data = self.folder(report)
        self.assertEqual(data["camera"],settings["camera"])
        self.assertEqual(len(data["instances"]),2)
        self.assertEqual(data["scenery"][0]["yaw"],45)
        self.assertEqual(data["scenery"][0]["id"],3)
        self.assertEqual(report["startupTicks"],4)

    def test_runner_allows_explicit_gpu_preference(self):
        report = self.call("export",target="browser",web=dict(fixtures.RUNNER,backend="webgpu"),format="folder")
        self.assertEqual(self.folder(report)["backend"],"webgpu")

    def test_custom_module_requires_explicit_local_trust(self):
        self.meta.write_text(json.dumps(dict(json.loads(self.original), asset2="models/pillar.glb")))
        self.place(json.loads((GUEST / "relay.json").read_text()), slots=True)
        module = GUEST / "relay.wasm"
        out = self.tmp / "custom.html"
        self.assertIn("--trust-module", self.cli(out, "--module", module, error=True))
        self.assertFalse(out.exists())
        self.call("export", target="browser", module=str(module), error=True)
        self.call("web", web=dict(mode="custom"), error=True)
        bad = self.tmp / "bad.wasm"
        bad.write_bytes(b"invalid")
        self.cli(out, "--module", bad, "--trust-module", error=True)
        self.assertFalse(out.exists())
        link = self.tmp / "linked.wasm"
        link.symlink_to(module)
        self.cli(out, "--module", link, "--trust-module", error=True)
        self.assertFalse(out.exists())
        report = self.cli(out, "--module", module, "--trust-module")
        self.assertEqual((report["mode"], report["startupTicks"]), ("custom", 4))
        data = fixtures.payload(out.read_bytes())
        self.assertEqual(base64.b64decode(data["wasm"].split(",")[1]), module.read_bytes())
        self.assertEqual([p["kind"] for p in data["instances"]], [1, 3])
        self.assertAlmostEqual(data["instances"][0]["yaw"], math.pi/2)
        folder = self.cli(self.tmp / "court", "--format", "folder", "--module", module, "--trust-module")
        packed = self.folder(folder)
        self.assertEqual(packed["instances"], data["instances"])
        self.assertNotIn("browser", self.call("inspect"))


if __name__ == "__main__":
    unittest.main()
