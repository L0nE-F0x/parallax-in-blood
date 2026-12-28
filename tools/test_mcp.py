"""Run with python3 -B tools/test_mcp.py. Set PARALLAX_MCP_GL_TEST=1 for GL."""

import base64
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import parallax_mcp as mcp
else:
    import parallax_mcp as mcp


def request(method, params=None):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}


def tool(name, /, **args):
    return request("tools/call", {"name": name, "arguments": args})


INIT = request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                              "clientInfo": {"name": "test", "version": "1"}})
ASSET = "models/lighthouse.glb"
SECOND = "models/lookout.glb"
PROJECT = mcp.ROOT


class BridgeTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(dir=PROJECT / "tools")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.enterContext(patch.object(mcp, "ROOT", self.root))
        for name in ("bin", "tools", "models"):
            (self.root / name).mkdir()
        (self.root / "bin/parallax").touch()
        (self.root / "bin/forge").touch()
        (self.root / ASSET).touch()
        self.server = mcp.Server()
        self.server.handle(INIT)

    def result(self, message, error=False):
        result = self.server.handle(message)["result"]
        self.assertEqual(result.get("isError", False), error, result.get("content", [])[:1])
        return result["content"]

    def line_session(self, messages):
        script = self.root / "tools/parallax_mcp.py"
        for name in ("parallax_mcp.py", "refine_blender.py", "prepare_glb.py"):
            shutil.copyfile(PROJECT / "tools" / name, script.parent / name)
        result = subprocess.run([sys.executable, "-I", str(script)],
                                input="\n".join(messages) + "\n", text=True,
                                capture_output=True, check=True, timeout=45)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_stdio_negotiation_and_recovery(self):
        notice = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        messages = [request("tools/list"), INIT, notice, request("ping"),
                    request("tools/list"), tool("list_models"), request("unknown")]
        results = self.line_session(["{", "!" * 70000] + [json.dumps(m) for m in messages])
        self.assertEqual([r["error"]["code"] for r in results[:3]], [-32700, -32600, -32002])
        self.assertEqual(results[3]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(results[4]["result"], {})
        self.assertEqual({t["name"] for t in results[5]["result"]["tools"]}, set(mcp.TOOLS))
        self.assertEqual(json.loads(results[6]["result"]["content"][0]["text"])["models"], [ASSET])
        self.assertEqual(results[7]["error"]["code"], -32601)

    def test_listing_excludes_symlinks_and_nested_files(self):
        (self.root / "imports").mkdir()
        (self.root / "imports/Prop 2.glb").touch()
        (self.root / "models/link.glb").symlink_to(self.root / ASSET)
        (self.root / "models/sub.glb").mkdir()
        data = json.loads(self.result(tool("list_models"))[0]["text"])
        self.assertEqual(data, {"models": [ASSET, "imports/Prop 2.glb"], "layouts": []})

    def test_layout_format_and_no_overwrite(self):
        self.result(tool("create_layout", name="first"))
        path = self.root / "layouts/first.pxs"
        self.result(tool("create_layout", name="first", exposure=5), error=True)
        self.assertEqual(path.read_text(), "PARALLAX 1\n0 3 8\n-218 1202 30 0\n")
        prop = dict(yaw=359, height=100, z=-1850, x=1850)
        self.result(tool("create_layout", name="max", exposure=-20, sun=10, cloud=0,
                         instances=[prop] * 16))
        self.assertEqual((self.root / "layouts/max.pxs").read_text(),
                         "PARALLAX 1\n-20 10 0\n" + "1850 -1850 100 359\n" * 16)

    def test_layout_slots_and_legacy_format(self):
        prop = dict(x=1, z=2, height=3, yaw=4)
        self.result(tool("create_layout", name="legacy", instances=[dict(prop, slot=0)]))
        self.assertEqual((self.root / "layouts/legacy.pxs").read_text(),
                         "PARALLAX 1\n0 3 8\n1 2 3 4\n")
        self.result(tool("create_layout", name="pair", sun=5,
                         instances=[prop, dict(prop, slot=1, x=20)]))
        self.assertEqual((self.root / "layouts/pair.pxs").read_text(),
                         "PARALLAX 2\n0 5 8\n1 2 3 4 0\n20 2 3 4 1\n")
        self.result(tool("create_layout", name="other", instances=[dict(prop, slot=1)]))
        self.assertEqual((self.root / "layouts/other.pxs").read_text(),
                         "PARALLAX 2\n0 3 8\n1 2 3 4 1\n")

    def test_reject_invalid_layouts_and_notifications(self):
        msg = tool("create_layout", name="invalid")
        del msg["id"]
        self.assertIsNone(self.server.handle(msg))
        prop = dict(x=1, z=2, height=3, yaw=4)
        for slot in (-1, 2, False, 1.0, "0", None):
            self.result(tool("create_layout", name="invalid",
                             instances=[dict(prop, slot=slot)]), error=True)
        for args in [{"name": "../out"}, {"name": ""}, {"sun": 11}, {"cloud": -1},
                     {"exposure": True}, {"extra": 1}, {"instances": []},
                     {"instances": [None]}, {"instances": [dict(prop, extra=1)]},
                     {"instances": [prop] * 17}, {"instances": [{"height": 30}]},
                     {"instances": [dict(prop, yaw=360)]}, {"instances": [dict(prop, x=3.1)]}]:
            self.result(tool("create_layout", **{"name": "invalid", **args}), error=True)
        self.assertFalse((self.root / "layouts").exists())

    def test_path_confinement(self):
        (self.root / "imports").symlink_to(self.root / "models")
        (self.root / "layouts").symlink_to(self.root / "models")
        (self.root / "models/link.glb").symlink_to(self.root / ASSET)
        with patch.object(subprocess, "run") as run:
            self.result(tool("refine_model", model=ASSET, name="out"), error=True)
            self.result(tool("forge_model", name="out"), error=True)
            self.result(tool("create_layout", name="file"), error=True)
            for model in ["imports/lighthouse.glb", "models/link.glb",
                          "../" + ASSET, str(self.root / ASSET), "models/../" + ASSET]:
                self.result(tool("render_preview", model=model), error=True)
                self.result(tool("render_preview", model=ASSET, second=model), error=True)
                self.result(tool("refine_model", model=model, name="out"), error=True)
            with (self.root / SECOND).open("wb") as oversized:
                oversized.truncate(128 * 1024 * 1024 + 1)
            self.result(tool("render_preview", model=ASSET, second=SECOND), error=True)
            self.result(tool("render_preview", model=ASSET, layout="../outside.pxs"), error=True)
            (self.root / "bin/previews").symlink_to(self.root / "models")
            self.result(tool("render_preview", model=ASSET), error=True)
            run.assert_not_called()

    def test_refinement_rejects_unsafe_arguments_and_malformed_models(self):
        args = {"model": ASSET, "name": "safe"}
        with patch.object(subprocess, "run") as run:
            for invalid in [{"name": "../bad"}, {"name": "a.glb"}, {"name": "--shell"},
                            {"model": "/var/foo.glb"}, {"model": "../x.glb"},
                            {"triangles": True}, {"triangles": 499}, {"triangles": 100001},
                            {"smooth": 3.1}, {"smooth": -1}, {"smooth": 5},
                            {"command": "quit"}, {"script": "test.py"}]:
                self.result(tool("refine_model", **{**args, **invalid}), error=True)
            self.result(tool("refine_model", **args), error=True)  # empty file
            source = self.root / ASSET
            blob = (PROJECT / "models/lookout.glb").read_bytes()
            size = struct.unpack_from("<I", blob, 12)[0]
            data = json.loads(blob[20:20+size])
            data["images"][0]["uri"] = "../external.png"
            chunk = json.dumps(data).encode()
            chunk += b" " * (-len(chunk) % 4)
            rest = blob[20+size:]
            source.write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 20+len(chunk)+len(rest),
                                           len(chunk), b"JSON") + chunk + rest)
            self.result(tool("refine_model", **args), error=True)
            run.assert_not_called()

    def test_refinement_isolated_blender_and_exclusive_publication(self):
        source = self.root / ASSET
        shutil.copyfile(PROJECT / "models/lookout.glb", source)
        original = source.read_bytes()
        req = tool("refine_model", model=ASSET, name="clean", triangles=10000, smooth=0)
        target = self.root / "imports/clean.glb"

        def process(cmd, **opts):
            self.assertEqual(opts["cwd"].parent, target.parent)
            self.assertEqual(opts["env"]["HOME"], str(opts["cwd"]))
            self.assertEqual(opts["stdin"], subprocess.DEVNULL)
            for option in ("--factory-startup", "--offline-mode", "--disable-autoexec"):
                self.assertIn(option, cmd)
            self.assertEqual(cmd[-2:], ["10000", "0"])
            self.assertNotEqual(Path(cmd[-4]), source)
            # Simulate a file appearing while Blender is still working.
            target.write_bytes(b"preserve")
            shutil.copyfile(cmd[-4], cmd[-3])
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(shutil, "which", return_value="blender"):
            with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 120)):
                message = self.result(req, error=True)[0]["text"]
                self.assertIn("120", message)
                self.assertFalse(list(target.parent.iterdir()))
            with patch.object(subprocess, "run", side_effect=process) as run:
                self.result(req, error=True)
                self.result(req, error=True)
                run.assert_called_once()
        self.assertEqual(target.read_bytes(), b"preserve")
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(list(target.parent.iterdir()), [target])

    @unittest.skipUnless(os.getenv("PARALLAX_MCP_BLENDER_TEST") == "1", "optional Blender + GL")
    def test_real_refinement_over_stdio_then_native_preview(self):
        prop = PROJECT / "imports/local-beacon.glb"
        if not prop.is_file():
            prop = PROJECT / "models/lookout.glb"
        shutil.copyfile(prop, self.root / ASSET)
        shutil.copy2(PROJECT / "bin/parallax", self.root / "bin/parallax")
        shutil.copytree(PROJECT / "shaders", self.root / "shaders")
        messages = [INIT, tool("refine_model", model=ASSET, name="light", triangles=4000),
                    tool("create_layout", name="first"),
                    tool("render_preview", model=ASSET, layout="layouts/first.pxs"),
                    tool("render_preview", model="imports/light.glb", layout="layouts/first.pxs")]
        results = self.line_session([json.dumps(m) for m in messages])
        for reply in results[1:]:
            self.assertFalse(reply["result"].get("isError"), reply)
        info = json.loads(results[1]["result"]["content"][0]["text"])
        self.assertLess(info["triangles"], info["input_triangles"])
        self.assertGreater(info["textures"], 0)
        self.assertEqual(info["model"], "imports/light.glb")
        self.assertEqual((self.root / ASSET).read_bytes(), prop.read_bytes())
        preview = json.loads(results[-1]["result"]["content"][0]["text"])["preview"]
        data = (self.root / preview).read_bytes()
        self.assertEqual(data[:8], mcp.PNG)
        self.assertEqual(struct.unpack_from(">II", data, 16), (1600, 900))
        before = json.loads(results[-2]["result"]["content"][0]["text"])["preview"]
        self.assertNotEqual(data, (self.root / before).read_bytes())

    def test_preview_command_and_cleanup(self):
        def render(cmd, **opts):
            self.assertEqual(cmd[:-1], ["./bin/parallax", "--scene", "harbor",
                                       "--model", ASSET, "--layout", "layouts/dock.pxs", "--capture"])
            self.assertEqual(opts["cwd"], self.root)
            self.assertRegex(cmd[-1], r"^bin/previews/[0-9a-f]{24}\.png$")
            path = self.root / cmd[-1]
            self.assertTrue(path.is_file())
            path.write_bytes(mcp.PNG + b"test")
            return subprocess.CompletedProcess(cmd, 0)

        self.result(tool("create_layout", name="dock"))
        msg = tool("render_preview", model=ASSET, layout="layouts/dock.pxs", include_image=True)
        with patch.object(subprocess, "run", side_effect=render):
            info, image = self.result(msg)
        self.assertEqual(base64.b64decode(image["data"]), mcp.PNG + b"test")
        path = self.root / json.loads(info["text"])["preview"]
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 30)):
            self.result(msg, error=True)
        self.assertEqual(list(path.parent.iterdir()), [path])
        with patch.object(mcp.secrets, "token_hex", return_value=path.stem):
            self.result(msg, error=True)
        self.assertEqual(path.read_bytes(), mcp.PNG + b"test")

    def test_forge_model_validation_and_confinement(self):
        with patch.object(subprocess, "run") as run:
            for invalid in [{"name": "../escape"}, {"name": "bad.glb"}, {"kind": "castle"},
                            {"seed": True}, {"seed": -1}, {"stories": 0}, {"stories": 6},
                            {"stories": True}, {"kind": "station", "stories": 2},
                            {"kind": "lookout", "bays": 2}, {"bays": 0}, {"bays": 5},
                            {"bays": False}]:
                self.result(tool("forge_model", **{"name": "ok", **invalid}), error=True)
            run.assert_not_called()

        def fake_forge(cmd, **opts):
            self.assertEqual(cmd, ["./bin/forge", "imports/dock01.glb",
                                   "--kind", "station", "--seed", "77", "--bays", "2"])
            self.assertEqual(opts["cwd"], self.root)
            out = self.root / cmd[1]
            out.write_bytes(b"glTF\x02\x00\x00\x00" + b"\x00" * 40)
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(subprocess, "run", side_effect=fake_forge) as run:
            content = self.result(tool("forge_model", name="dock01", kind="station", seed=77, bays=2))
            info = json.loads(content[0]["text"])
            self.assertEqual(info["model"], "imports/dock01.glb")
            self.assertEqual(info["bytes"], 48)
            # Refuses overwrite without calling subprocess again.
            self.result(tool("forge_model", name="dock01", kind="station", seed=77, bays=2), error=True)
            run.assert_called_once()

    @unittest.skipUnless(os.getenv("PARALLAX_MCP_GL_TEST") == "1", "optional native GL integration")
    def test_real_renderer_over_stdio(self):
        for name in [ASSET, SECOND, "bin/parallax"]:
            shutil.copy2(PROJECT / name, self.root / name)
        if (PROJECT / "bin/forge").is_file():
            shutil.copy2(PROJECT / "bin/forge", self.root / "bin/forge")
        shutil.copytree(PROJECT / "shaders", self.root / "shaders")
        pair = [dict(x=-218, z=1202, height=30, yaw=0, slot=1),
                dict(x=-194, z=1240, height=12, yaw=105)]
        messages = [INIT, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    tool("create_layout", name="sample"),
                    tool("create_layout", name="pair", instances=pair),
                    tool("render_preview", model=ASSET, layout="layouts/sample.pxs"),
                    tool("render_preview", model=ASSET, layout="layouts/pair.pxs"),
                    tool("render_preview", model=ASSET, second=ASSET, layout="layouts/pair.pxs")]
        if (PROJECT / "bin/forge").is_file():
            messages.extend([
                tool("forge_model", name="harbor_station", kind="station", seed=77, bays=2),
                tool("render_preview", model="imports/harbor_station.glb", layout="layouts/sample.pxs"),
            ])
        replies = self.line_session([json.dumps(m) for m in messages])
        preview_indices = [3, 4, 5]
        if (PROJECT / "bin/forge").is_file():
            forge_reply = replies[6]["result"]
            self.assertFalse(forge_reply.get("isError"), forge_reply)
            forge_info = json.loads(forge_reply["content"][0]["text"])
            self.assertEqual(forge_info["model"], "imports/harbor_station.glb")
            self.assertGreater(forge_info["bytes"], 1000)
            preview_indices.append(7)
        images = []
        for idx in preview_indices:
            result = replies[idx]["result"]
            self.assertFalse(result.get("isError"), result)
            preview = json.loads(result["content"][0]["text"])["preview"]
            data = (self.root / preview).read_bytes()
            self.assertEqual(data[:8], mcp.PNG)
            self.assertEqual(struct.unpack_from(">II", data, 16), (1600, 900))
            images.append(data)
        self.assertNotEqual(images[1], images[2])
        if len(images) == 4:
            self.assertNotEqual(images[0], images[3])


if __name__ == "__main__":
    unittest.main()
