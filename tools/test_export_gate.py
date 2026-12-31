"""An author's checked run must survive packaging. Enable real native exports with PARALLAX_MCP_GL_TEST=1."""
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import web_export
from test_game_mcp import GameCase, GL, SDK
from test_project_mcp import Stdio

WEB = (SDK / "browser/play/play.wasm").is_file() and shutil.which("node")
STEP = {"steps": [{"ticks": 30, "x": 100, "dash": True}]}


class GateTests(GameCase):
    def refuse_gate(self, replay, target="native", revision=None):
        return self.refuse("export", revision=revision or self.base["revision"], target=target, replay=replay)

    @unittest.skipUnless(WEB, "Needs the browser player")
    def test_webgpu_is_a_presentation_choice(self):
        rev = self.base["revision"]
        self.assertIn("target=browser", self.refuse("export", revision=rev, backend="webgpu"))
        self.assertIn("backend=webgpu", self.refuse("export", revision=rev, target="browser", gpu_effects=True))
        self.assertIn("browser frames", self.refuse("replay", plan=STEP, backend="webgpu", include_image=False))
        self.assertIn("gpu_effects=true", self.refuse("export", revision=rev, target="browser", backend="webgpu", gpu_contacts=True))
        self.assertIn("gpu_effects=true", self.refuse("replay", plan=STEP, gpu_contacts=True))
        self.assertIn("backend=webgpu", self.refuse("export", revision=rev, target="browser", gpu_light=False))
        self.assertIn("backend=webgpu", self.refuse("replay", plan=STEP, include_image=True, gpu_light=False))
        plain = self.call("export", revision=rev, target="browser", format="folder", backend="webgpu", gpu_light=False)
        folder = (self.library / plain["player"]).parent
        doc = json.loads((folder / json.loads((folder / "parallax-web.json").read_text())["scene"]).read_text())
        self.assertEqual((plain["gpu_light"], doc["gpu_light"]), (False, False))
        receipts = []
        for backend in ("webgl2", "webgpu"):
            gpu = backend == "webgpu"
            result = self.call("export", revision=rev, target="browser", format="folder",
                               backend=backend, gpu_effects=gpu, gpu_contacts=gpu, replay=dict(STEP, min_score=0))
            folder = (self.library / result["player"]).parent
            scene = json.loads((folder / "parallax-web.json").read_text())["scene"]
            doc = json.loads((folder / scene).read_text())
            self.assertEqual((doc["backend"], doc.get("gpu_effects", False)), (backend, gpu))
            self.assertEqual(result["requested_backend"], backend)
            self.assertEqual((result["gpu_light"], "gpu_light" in doc), (gpu, False))
            self.assertEqual((result["gpu_contacts"], doc.get("gpu_contacts", False)), (gpu, gpu))
            receipts.append((doc["payload"], doc["wasm"], result["checked"]["digest"]))
        self.assertEqual(*receipts)

    def test_invalid_or_over_budget_stops_before_pack(self):
        with patch.object(game_tools, "pack", side_effect=AssertionError("should not pack")):
            for replay in (dict(status="won", steps=[]), dict(status="won", steps=[dict(ticks=1)] * 513),
                           dict(status="lost", steps=[dict(ticks=7201)]), dict(status="playing", steps=[dict(ticks=True)]),
                           dict(STEP, min_score=-1), dict(STEP, min_score=True), dict(STEP, seed=1, status="won")):
                self.refuse_gate(replay)
            self.assertIn("status or min_score", self.refuse_gate(STEP, "browser"))
            far = dict(steps=[dict(ticks=7200)] * 10 + [dict(ticks=1)], status="won")
            self.assertIn("72000", self.refuse_gate(far))

    def test_refusal_includes_the_observed_result_without_publishing(self):
        for target in ("browser", "native"):
            for plan in (dict(STEP, status="won"), dict(STEP, min_score=1), dict(STEP, status="playing", min_score=1)):
                self.assertFalse(self.call("replay", plan=plan, seed=1, include_image=False)["as_planned"])
                reason = self.refuse_gate(plan, target)
                for word in ("tick 30", "status=playing", "score=0", "project_replay", "seed=1"):
                    self.assertIn(word, reason)
        self.assertFalse((self.root / "builds").exists())

    def test_multiple_levels_or_own_code_do_not_fall_back_to_pilots(self):
        gate = dict(STEP, status="playing")
        second = self.call("level", action="copy", name="Again", level=1, revision=self.base["revision"])
        self.assertIn("replay.levels", self.refuse_gate(gate, revision=second["revision"]))
        for bad in (dict(gate, levels=[STEP]), dict(levels=[STEP]*3), dict(levels=[{"steps": []}]),
                    dict(levels=[dict(steps=[dict(ticks=7200)]*6)]*2)):
            self.refuse_gate(dict(bad, status="won"), revision=second["revision"])
        self.call("level", action="remove", level=2, revision=second["revision"])
        self.call("code", action="write", files=[dict(name="game.blood", text="namespace game\n")])
        self.assertIn("build", self.refuse_gate(gate, "browser", self.call("inspect")["revision"]))

    def test_streamed_world_checks_the_authored_route_before_export(self):
        made = self.patch(dict(op="add", x=0.5, z=3, height=2, yaw=0), large_world=True)
        args = dict(revision=made["revision"])
        for target in ("native", "browser"):
            error = self.refuse_gate(dict(STEP, min_score=99999), target=target, **args)
            self.assertIn("tick 30", error)
            self.assertIn("status=playing", error)
        self.assertFalse((self.root / "builds").exists())

    @unittest.skipUnless(WEB, "Needs Node and make play-web")
    def test_streamed_world_publishes_only_the_verified_interactive_files(self):
        marker = self.call("model", revision=self.base["revision"], models=[
            dict(name="Road post", parts=[dict(shape="rounded_box", size=[1, 1, 1])])])
        slot = marker["models"][0]["slot"]
        # Slot 0 is a rig originally measured in bind pose. Both players
        # need the standing footprint to render this copy as scenery.
        made = self.patch(dict(op="add", slot=slot, x=0.5, z=3, height=2, yaw=0, solid=True),
                          dict(op="add", slot=0, x=6.5, z=3, height=2, yaw=0), large_world=True)
        gate = dict(STEP, status="playing", min_score=0)
        expected = self.call("replay", plan=gate, seed=1, include_image=False)
        targets = [dict(target="browser", format="folder")]
        if GL:
            targets.append(dict(target="native"))
            if (SDK / "bin/player").is_file():
                targets.append(dict(host="blood"))
        for args in targets:
            with self.subTest(**args):
                result = self.call("export", revision=made["revision"], replay=gate, **args)
                self.assertEqual(result["checked"]["gate"], dict(status="playing", min_score=0))
                self.assertNotIn("warning", result["checked"])
                for field in ("digest", "ticks", "status", "health", "score"):
                    self.assertEqual(result["checked"][field], expected[field])
                if args.get("target") == "browser":
                    folder = (self.library / result["player"]).parent
                    scene = json.loads((folder / "parallax-web.json").read_text())["scene"]
                    doc = json.loads((folder / scene).read_text())
                    self.assertIn("land", doc)
                    self.assertNotIn("replay", doc)
        self.refuse_gate(dict(STEP, status="won"), "browser", made["revision"])
        self.assertFalse(list(self.root.rglob("proof-author.json")))

    @unittest.skipUnless(WEB, "Needs Node and make play-web")
    def test_wasm_reports_the_same_outcome_and_receives_only_steps_and_seed(self):
        real = web_export.play_check

        def disagree(base, project, folder, proof):
            self.assertEqual(proof, dict(STEP, seed=1))
            report = real(base, project, folder, proof)
            report["replay"]["score"] += 1  # The digest is still right.
            return report

        with patch.object(web_export, "play_check", disagree):
            self.assertIn("disagrees on score", self.refuse_gate(dict(STEP, min_score=0), "browser"))
        self.assertFalse((self.root / "builds").exists())

    @unittest.skipUnless(WEB, "Needs Node and make play-web")
    def test_gate_does_not_change_the_interactive_page_or_claim_five_attempts(self):
        args = dict(revision=self.base["revision"], target="browser")
        normal = self.call("export", **args)
        for gate in ({"min_score": 0}, {"status": "playing"}):
            result = self.call("export", **args, replay={**STEP, **gate})
            self.assertEqual(result["sha256"], normal["sha256"])
            self.assertEqual(result["checked"]["gate"], gate)
            self.assertNotIn("warning", result["checked"])
        self.refuse_gate(dict(STEP, status="lost"), "browser")  # Keep all three earlier builds.


@unittest.skipUnless(GL and WEB, "Set PARALLAX_MCP_GL_TEST=1 and build native and web players")
class ShippedGames(GameCase):
    def test_stdio_headless_native_and_both_browser_formats(self):
        client = Stdio(self, self.library)

        def call(name, **args):
            result = client.call(name, project="test", **args)
            self.assertFalse(result.get("isError"), result["content"][0])
            return result["structuredContent"]

        won = call("replay", pilot="expert", seed=1, include_plan=True, include_image=False)
        self.assertEqual(won["status"], "won")
        gate = dict(status="won", min_score=won["score"])
        replay = dict(won["plan"], **gate)
        expected = call("replay", plan=replay, include_image=False, seed=1)
        self.assertTrue(expected["as_planned"])
        targets = [dict(target="native"), dict(target="browser", format="html"), dict(target="browser", format="folder")]
        if (SDK / "bin/player").is_file():
            targets.append(dict(host="blood"))
        for args in targets:
            with self.subTest(**args):
                published = call("export", revision=self.base["revision"], replay=replay, **args)
                actual = published["checked"]
                self.assertTrue(actual["replayed"])
                self.assertEqual(actual["gate"], gate)
                for field in ("status", "ticks", "score", "health", "seed", "digest"):
                    self.assertEqual(actual[field], expected[field])
                file = self.library / published["player"]
                if args.get("format") == "folder":
                    scene = json.loads((file.parent / "parallax-web.json").read_text())["scene"]
                    self.assertNotIn("replay", json.loads((file.parent / scene).read_text()))
                else:
                    self.assertTrue(file.is_file())
                    self.assertFalse(list(file.parents[1].rglob("proof-author.json")))


if __name__ == "__main__":
    unittest.main()
