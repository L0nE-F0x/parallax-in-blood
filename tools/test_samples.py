"""Every model in the kit comes from a script in the kit.

The scripts run again, in a copy, and must give the same bytes. A model without
a script here fails the test: models from other games or from a generator must
not travel with the app.
"""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pack

FORGE = ROOT / "bin" / ("forge.exe" if os.name == "nt" else "forge")
BUILDINGS = {"models/lighthouse.glb": "lighthouse", "models/rowboat.glb": "rowboat", "models/lookout.glb": "lookout"}
SCRIPTS = {"star.py": ("star.glb",), "relay.py": ("orb.glb", "paddle.glb"), "observatory.py": ("meridian.glb",)}
FOXES = ("browser/skin/fox.glb", "browser/skin/keeper.glb", "browser/samples/fox-idle.glb")
RIGS = ("tools/rigs/tinker.glb", "tools/rigs/ray.glb")
MODELS = {*BUILDINGS, *(f"browser/samples/{name}" for names in SCRIPTS.values() for name in names), *FOXES, *RIGS}


def run(*command, **options):
    subprocess.run([str(part) for part in command], check=True, timeout=120, stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE, **options)


class Samples(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="samples-")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def same(self, made, name):
        self.assertTrue(made.read_bytes() == (ROOT / name).read_bytes(), f"{name} is not what its script makes")

    def test_the_kit_holds_only_models_with_a_script(self):
        self.assertEqual({name for name in pack.REQUIRED if name.endswith((".glb", ".gltf", ".fbx", ".obj", ".blend"))}, MODELS)
        for name in sorted(MODELS):
            data = (ROOT / name).read_bytes()
            asset = json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])["asset"]
            maker = "Khronos glTF Blender I/O" if name in RIGS else "Parallax"
            self.assertTrue(asset["generator"].startswith(maker), f"{name}: {asset}")
            self.assertNotIn(b"ApexForge", data, name)  # People get these files in their own games.

    @unittest.skipUnless(FORGE.is_file(), "needs bin/forge")
    def test_forge_makes_the_buildings_and_the_boat(self):
        for name, kind in BUILDINGS.items():
            made = self.work / f"{kind}.glb"
            run(FORGE, made, "--kind", kind)
            self.same(made, name)

    def test_python_makes_the_pieces_of_the_browser_starters(self):
        for script, names in SCRIPTS.items():
            shutil.copyfile(ROOT / "browser/samples" / script, self.work / script)
            run(sys.executable, "-B", script, cwd=self.work)
            for name in names:
                self.same(self.work / name, f"browser/samples/{name}")

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_node_makes_the_foxes(self):
        shutil.copytree(ROOT / "browser", self.work / "browser")
        for name in FOXES:
            (self.work / name).unlink()
        skin = self.work / "browser/skin"
        run("node", skin / "generate.mjs")
        run("node", skin / "generate.mjs", "--keeper")
        run("node", skin / "proxy.mjs", skin, self.work / FOXES[2])
        for name in FOXES:
            self.same(self.work / name, name)

    @unittest.skipUnless(os.environ.get("PARALLAX_MCP_BLENDER_TEST") == "1", "PARALLAX_MCP_BLENDER_TEST=1 runs Blender")
    def test_blender_makes_the_two_rigs(self):
        run("blender", "--background", "--factory-startup", "--python", ROOT / "tools/rigs/make.py", "--", self.work)
        for name in RIGS:
            self.same(self.work / Path(name).name, name)


if __name__ == "__main__":
    unittest.main()
