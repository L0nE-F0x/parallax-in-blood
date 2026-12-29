"""Browser authoring through MCP and px. Uses private grid data and the real Node/Wasm preflight."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import grid_primitives, project_mcp as project, test_adopt_glb, web_export
    from .test_project_mcp import SDK, Stdio, bridge, request, tool
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import grid_primitives
    import project_mcp as project
    import test_adopt_glb
    import web_export
    from test_project_mcp import SDK, Stdio, bridge, request, tool


TITLE = "Café </script><script>attack()</script>"
EXTENSION = b'"custom": {"browser":[1.2300, {"ignored":"}"}]}'
TINT = dict(id=2, color="#abcDEF")
GALLERY = dict(mode="gallery", tints=[TINT])
FIRST = dict(id=1, guide=True, kind="coin")
NEXT = dict(id=2, guide=True, kind="gate")
RUNNER = dict(mode="runner", markers=[NEXT, FIRST], companion=1)


def payload(page):
    text = page.decode("utf-8")
    return json.loads(text.split('<script type="application/json" id="px-data">', 1)[1].split("</script>", 1)[0])


@unittest.skipUnless(os.name == "posix", "Requires POSIX directory locking")
class BrowserExport(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.library = self.tmp / "projects"
        self.root = self.library / "test"
        self.enterContext(patch.dict(os.environ, PARALLAX_PROJECTS=str(self.library),
                                     PARALLAX_PROPOSALS_ONLY="0", PARALLAX_REVIEW_LEAD="0"))
        (self.root / "models").mkdir(parents=True)
        cube, wall, *_ = grid_primitives.write_models(self.root / "models")
        self.cube = self.root / cube
        self.meta = self.root / "parallax.json"
        self.scene = self.root / "scene.pxs"
        # An older project on purpose. It must open and export, and keep its mark.
        doc = dict(schema=1, project=TITLE, engine_version="0.1.0", blood_toolchain="0.0.24",
                   world="grid", scene=self.scene.name, model=cube, second=wall)
        self.original = json.dumps(doc).encode()[:-1] + b",\n  " + EXTENSION + b"\n}\n"
        self.meta.write_bytes(self.original)
        self.scene.write_bytes(b"PARALLAX 5\n0 3 8 3" + b" -1 -1"*8 +
                               b"\n0 4 1 0 0 1 Train Track/Launch\n0 0 1 0 0 2 Coin Track/Loop\n")
        self.server = bridge.Server()
        self.server.handle(request("initialize"))
        self.rev = self.call("inspect")["revision"]

    def call(self, name, /, *, error=False, **args):
        if name != "inspect":
            args.setdefault("revision", self.rev)
        result = self.server.handle(tool(name, project="test", **args))["result"]
        self.assertEqual(result.get("isError", False), error, result["content"][0])
        return result if error else result["structuredContent"]

    def test_proposal_clients_cannot_publish_and_native_rejects_web_options(self):
        with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1"):
            client = Stdio(self, self.library)
        tools = {item["name"] for item in client.send(request("tools/list"))["result"]["tools"]}
        self.assertIn("project_inspect", tools)
        self.assertFalse(tools.intersection({"project_web", "project_export"}))
        with patch.object(project, "export") as native:
            self.call("export", target="native", web=GALLERY, error=True)
            native.assert_not_called()

    def test_concurrent_scene_edit_during_preflight_aborts_export(self):
        original = web_export.preflight
        before = self.scene.read_bytes()
        changed = before.replace(b"Track/Loop", b"Track/Split")

        def edit(base, document):
            report = original(base, document)
            self.scene.write_bytes(changed)
            return report

        with patch.object(web_export, "preflight", side_effect=edit):
            result = self.call("export", target="browser", error=True)
        self.assertEqual(result["structuredContent"]["error"], "stale_revision")
        self.assertEqual(self.scene.read_bytes(), changed)
        self.assertFalse((self.root / "builds").exists())

    def test_settings_dry_run_replace_stale_and_undo(self):
        preview = self.call("web", web=GALLERY, dry_run=True)
        self.assertEqual(preview["changes"], {"browser": [None, GALLERY]})
        self.assertEqual(preview["revision"], self.rev)
        self.assertEqual(self.meta.read_bytes(), self.original)
        self.assertFalse((self.root / ".mcp-history").exists())
        saved = self.call("web", web=GALLERY)
        before = self.meta.read_bytes()
        self.assertIn(EXTENSION, before)
        self.assertEqual(self.call("inspect")["browser"], GALLERY)
        self.assertEqual(self.call("web", web={}, error=True)["structuredContent"]["error"], "stale_revision")
        changed = self.call("web", web=RUNNER, revision=saved["revision"])
        self.assertEqual(changed["changes"], {"browser": [GALLERY, RUNNER]})
        self.assertIn(EXTENSION, self.meta.read_bytes())
        self.assertEqual(self.call("inspect")["browser"], RUNNER)
        # Only the native preview associated with project_revert is stubbed.
        with patch.object(project, "render", return_value=b"image"):
            restored = self.call("revert", revision=changed["revision"], snapshot=changed["snapshot"])
            self.assertEqual(self.meta.read_bytes(), before)
            self.call("revert", revision=restored["revision"], snapshot=saved["snapshot"])
        self.assertEqual(self.meta.read_bytes(), self.original)

    def test_stdio_gallery_and_cli_are_identical_no_overwrite(self):
        client = Stdio(self, self.library)

        def remote(name, **args):
            result = client.call(name, project="test", **args)
            self.assertFalse(result.get("isError"), result["content"][0])
            return result["structuredContent"]

        rev = remote("web", web=GALLERY, revision=self.rev)["revision"]
        (self.root / "main.js").write_text("untrustedProjectScript()")
        report = remote("export", target="browser", revision=rev)
        page = (self.library / report["player"]).read_bytes()
        self.assertEqual(report["sha256"], hashlib.sha256(page).hexdigest())
        self.assertEqual((report["size"], report["models"], report["triangles"]), (len(page), 1, 12))
        self.assertNotIn(b"untrustedProjectScript", page)
        self.assertNotIn(b"<script>attack()", page)
        data = payload(page)
        self.assertEqual(data["name"], TITLE)
        self.assertNotIn("tint", data["instances"][0])
        self.assertEqual(data["instances"][1]["tint"], TINT["color"])
        self.assertNotIn("uri", data["assets"][1])
        self.assertEqual(data["assets"][0]["uri"], web_export.encode("model/gltf-binary", self.cube.read_bytes()))
        destination = self.tmp / "a player.html"
        command = [sys.executable, "-I", "-B", SDK / "tools/px.py", "web", self.root, "--out", destination]
        cli = subprocess.run(command, check=True, capture_output=True, timeout=45)
        self.assertEqual(json.loads(cli.stdout), dict(report, player=str(destination)))
        self.assertEqual(destination.read_bytes(), page)
        destination.write_bytes(b"keep")
        self.assertNotEqual(subprocess.run(command, capture_output=True, timeout=45).returncode, 0)
        self.assertEqual(destination.read_bytes(), b"keep")

    def test_runner_typed_roles_blood_pilot_and_one_shot_override(self):
        (self.root / "browser.mp3").write_bytes(b"ignored without a pin")
        report = self.call("export", target="browser", web=RUNNER)
        self.assertEqual((report["mode"], report["rows"], report["sections"]), ("runner", 2, 2))
        self.assertEqual(report["pilot"]["ticks"], 14400)
        self.assertGreater(report["pilot"]["coins"], 0)
        self.assertGreater(report["pilot"]["score"], 0)
        data = payload((self.library / report["player"]).read_bytes())
        self.assertNotIn("music", data)
        self.assertEqual([(row["id"], row["kind"]) for row in data["instances"]], [(1, "coin"), (2, "gate")])
        self.assertEqual(base64.b64decode(data["wasm"].split(",")[1]), (SDK / "browser/runner/runner.wasm").read_bytes())
        self.assertEqual(self.meta.read_bytes(), self.original)
        self.assertEqual(self.call("inspect")["revision"], self.rev)

    def test_scenery_attaches_to_guide_and_rejects_lane_intrusions(self):
        settings = dict(RUNNER, title="Frost Dash", tints=[dict(id=3, color="#91E1FF")])
        board = self.scene.read_bytes().replace(b"0 3 8 3 ", b"0 3 8 4 ")
        for x, z in ((0,4), (7,2), (15,4), (7,4)):
            self.scene.write_bytes(board + f"{x} {z} 2 30 0 3 Sign Props/Launch\n".encode())
            self.rev = self.call("inspect")["revision"]
            result = self.call("export", target="browser", web=settings, error=(x,z)!=(7,4))
        page = (self.library / result["player"]).read_bytes()
        self.assertIn(b"<span>FROST</span><span>DASH</span>", page)
        self.assertNotIn(b"Railrift", page)
        scene = payload(page)
        self.assertEqual([s["slot"] for s in scene["assets"]], [0])
        self.assertEqual(scene["instances"][-1]["anchor"], FIRST["id"])
        self.assertEqual(scene["instances"][-1]["tint"], "#91E1FF")
        self.assertEqual(len(list((self.root/"builds").iterdir())), 1)

    def test_reject_invalid_bindings_before_publication(self):
        for settings in (dict(tints=[TINT, TINT]), dict(tints=[dict(TINT, id=8)]),
                         dict(tints=[dict(TINT, color="#fff")]), dict(tints=[dict(TINT, id=True)]),
                         dict(markers=[FIRST]), dict(mode="gallery", music="0"*64),
                         dict(RUNNER, tints=[TINT]), dict(RUNNER, companion=7),
                         dict(RUNNER, title="one"), dict(RUNNER, title="</span> script"),
                         dict(RUNNER, markers=[FIRST, FIRST]), dict(RUNNER, markers=[NEXT]),
                         dict(RUNNER, markers=[FIRST, dict(NEXT, kind="train")]),
                         dict(RUNNER, markers=[FIRST, dict(NEXT, guide=False)]),
                         dict(RUNNER, markers=[FIRST, dict(NEXT, id=3)]), dict(script="main.js")):
            with self.subTest(web=settings):
                self.call("web", web=settings, error=True)
                self.call("export", target="browser", web=settings, error=True)
        self.assertEqual(self.meta.read_bytes(), self.original)
        self.assertFalse((self.root / "builds").exists())

    def test_music_pin_content_and_symlink(self):
        track = self.root / "browser.mp3"
        data = b"ID3" + bytes(16)  # Header fixture only. No audio decoding.
        pin = hashlib.sha256(data).hexdigest()
        settings = dict(RUNNER, music=pin)
        self.call("web", web=settings, error=True)
        track.write_bytes(data)
        saved = self.call("web", web=settings)
        rev = saved["revision"]
        result = self.call("export", target="browser", revision=rev)
        page = (self.library / result["player"]).read_bytes()
        self.assertEqual(payload(page)["music"], web_export.encode("audio/mpeg", data))
        track.write_bytes(data + b"changed")
        self.call("export", target="browser", revision=rev, error=True)
        track.write_bytes(b"bad")
        self.call("web", revision=rev, web=dict(RUNNER, music=hashlib.sha256(b"bad").hexdigest()), error=True)
        track.unlink()
        other = self.tmp / "other"
        other.write_bytes(data)
        track.symlink_to(other)
        self.call("export", target="browser", revision=rev, error=True)

    @unittest.skipUnless(test_adopt_glb.PILLOW, "Needs Pillow with WebP to make the picture")
    def test_an_import_with_webp_pictures_arrives_and_says_what_changed(self):
        imports = self.root / "imports"
        imports.mkdir()
        raw = test_adopt_glb.quad([("image/webp", test_adopt_glb.picture("WEBP", quality=90))] * 3)
        (imports / "door.glb").write_bytes(raw)
        with patch.object(project, "render", return_value=b"image"):
            added = self.call("add_asset", asset="project_glb", file="door.glb", sha256=hashlib.sha256(raw).hexdigest())
        self.assertEqual(added["changed"], ["3 WebP pictures are now PNG or JPEG."])
        self.assertEqual((imports / "door.glb").read_bytes(), raw)
        row, = added["changes"]["assets"]
        self.assertEqual(row["slot"], added["added_slot"])
        path = row["model"][1]
        self.assertRegex(path, r"^models/door_[0-9a-f]{16}\.glb$")
        made = (self.root / path).read_bytes()
        self.assertEqual({mime for mime, _ in test_adopt_glb.pictures_of(made)}, {"image/jpeg"})

    def test_pinned_import_binds_snapshot_then_gallery_embeds_it(self):
        imports = self.root / "imports"
        imports.mkdir()
        source = imports / "object.glb"
        model = self.cube.read_bytes()
        args = dict(asset="project_glb", file=source.name, sha256=hashlib.sha256(model).hexdigest())
        source.symlink_to(self.cube)
        self.call("add_asset", error=True, **args)
        source.unlink()
        source.write_bytes(model + b"changed")
        self.call("add_asset", error=True, **args)
        source.write_bytes(model)
        with patch.object(project, "render", return_value=b"image"):
            added = self.call("add_asset", **args)
            source.unlink()
            scene = self.call("patch", revision=added["revision"],
                              operations=[dict(op="edit", id=2, slot=added["added_slot"])])
        result = self.call("export", target="browser", revision=scene["revision"])
        data = payload((self.library / result["player"]).read_bytes())
        self.assertEqual(data["assets"][added["added_slot"]]["uri"], web_export.encode("model/gltf-binary", model))

    def test_malformed_geometry_and_linked_build_destination_fail_closed(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        builds = self.root / "builds"
        builds.symlink_to(outside, target_is_directory=True)
        self.call("export", target="browser", error=True)
        self.assertEqual(list(outside.iterdir()), [])
        builds.unlink()
        model = self.cube.read_bytes()
        self.cube.write_bytes(model[:12] + bytes(len(model)-12))
        rev = self.call("inspect")["revision"]
        error = self.call("export", target="browser", revision=rev, error=True)
        self.assertIn("Model 0", error["content"][0]["text"])
        self.assertFalse(builds.exists())


if __name__ == "__main__":
    unittest.main()
