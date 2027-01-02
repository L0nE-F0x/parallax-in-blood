"""Models with fewer triangles for the distance: used far away, never close by, and the game does not notice.

Needs what tools/test_acting.py needs. PARALLAX_FAR_PICTURES=folder keeps the pictures.
"""
import base64
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import project_mcp as project
import test_acting
from test_bodies import SDK, Yard, tool

Base = type("Base", (test_acting.Acting,), {name: None for name in dir(test_acting.Acting) if name.startswith("test_")})


@unittest.skipUnless(os.getenv("PARALLAX_MCP_GL_TEST") == "1" and (os.getenv("PARALLAX_CHROME") or shutil.which("google-chrome-stable")),
                     "Set PARALLAX_MCP_GL_TEST=1. Needs both native players and Chrome.")
class FarModels(Base):
    def scene_with(self, *places, rig="ray", scale=100):
        """One model from elsewhere at some distances from an eye that looks along z."""
        (self.root / "imports").mkdir(exist_ok=True)
        shutil.copy(SDK / f"tools/rigs/{rig}.glb", self.root / "imports" / "Guest.glb")
        seen = self.call("add_asset", asset="project_file", file="Guest.glb", dry_run=True)
        self.call("add_asset", asset="project_file", file="Guest.glb", **({"source_hash": seen["source_hash"]} if "source_hash" in seen else {}))
        slots = {Path(a["model"]).name.split(".")[0].split("_")[0].lower(): a["slot"] for a in self.call("inspect")["assets"]}
        y = Yard(slots)
        y.ops += [dict(op="remove", id=i) for i in (2, 3, 4, 5, 6)]
        y.ops += [dict(op="game", health=9, win=[], time_limit=900, bound_x=0, bound_z=0, camera="first_person", control="walk",
                       camera_fov=60, music="none"), dict(op="edit", id=1, x=0, z=0, yaw=180, height=3)]
        for k, (x, z) in enumerate(places):
            y.add(f"guest{k}", "guest", x, z, 2, role="scenery", scale=scale)
        return self.call("patch", operations=y.ops)["added_ids"]

    def look(self, name):
        frames = {}
        for backend, player in (("webgl2", "c"), ("webgpu", "blood")):
            reply = self.server.handle(tool("replay", project="Yard", revision=project.Project(self.root).revision,
                                            host="both", native_player=player, backend=backend, size="960x540",
                                            plan={"steps": [{"ticks": 240}]}, moments=["200"]))["result"]
            self.assertFalse(reply.get("isError"), reply["content"][0].get("text", "")[:600])
            result = reply["structuredContent"]
            self.assertTrue(result["digests_match"])
            native, web = result["frames"]
            self.assertEqual(native["host"], "native")
            self.assertEqual(web["renderer"]["backend"], backend)
            frames[player], frames[backend] = native, web
            keep = os.environ.get("PARALLAX_FAR_PICTURES")
            if keep:
                data = base64.b64decode(next(c["data"] for c in reply["content"] if c["type"] == "image"))
                Path(keep, f"{name}-{player}-{backend}.png").write_bytes(data)
                Path(keep, f"{name}-{player}-{backend}.json").write_text(json.dumps(result, indent=2))
        self.assertEqual(len({f["digest"] for f in frames.values()}), 1)
        for f in frames.values():
            self.assertEqual(f["tick"], 200)
            self.assertEqual(f["renderer"]["calls"], 3)
            self.assertEqual(f["renderer"]["full_triangles"], 2512)
        return {key: f["renderer"]["triangles"] for key, f in frames.items()}

    def test_multi_material_guest_keeps_detail_up_close_and_costs_less_at_distance(self):
        guest, = self.scene_with((0, -12))
        near = self.look("near")
        self.call("patch", operations=[dict(op="edit", id=guest, x=8, z=-90)])
        far = self.look("far")
        # Exactly the 2,512 triangles of ray.glb across three materials.
        # Nothing should draw the hidden first-person body.
        self.assertEqual(set(near.values()), {2512}, near)
        for counts in (near, far):
            self.assertEqual(counts["c"], counts["blood"])
            self.assertEqual(counts["webgl2"], counts["webgpu"])
        for host in near:
            with self.subTest(host=host):
                self.assertGreater(far[host], 0)
                self.assertLess(far[host], near[host] * .8, (host, near, far))


if __name__ == "__main__":
    unittest.main()
