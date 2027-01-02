"""Test the packaged host from a separate working directory with no source tree."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import player, project_review
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import player
    import project_review

ROOT = Path(__file__).resolve().parents[1]
EXT = ".exe" if os.name == "nt" else ""
HOST = ROOT / "bin" / ("parallax" + EXT)
PX = [sys.executable, "-I", "-B", ROOT / "tools/px.py"]
BUILD = [sys.executable, "-I", "-B", ROOT / "tools/player.py"]

# What the exporter gets back from a player that drew its check frame.
DRAWN = subprocess.CompletedProcess([], 0, stderr=b"")


class Player(unittest.TestCase):
    def invoke(self, *args, ok=True):
        env = dict(os.environ, SDL_AUDIO_DRIVER="dummy")
        if sys.platform.startswith("linux"):
            env["SDL_VIDEODRIVER"] = "offscreen"
        p = subprocess.run(args, cwd=self.work, env=env, capture_output=True, timeout=120, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        return p

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="player test ")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.project = self.work / "source project"
        self.out = self.work / "output"
        self.invoke(*PX, "new", self.project, "--name", "gull", "--template", "harbor")

    def test_studio_reports_only_the_new_build_and_a_safe_reason_for_failure(self):
        project = self.work / "Kebun hujan 京都"
        self.project.rename(project)
        builds = project / "builds"
        builds.write_bytes(b"keep me")
        failed = self.invoke(*BUILD, project, "--studio", ok=False)
        self.assertIn("Desktop export failed. Check that builds is a folder", failed.stdout)
        self.assertIn("Player build failed.", failed.stderr)
        self.assertEqual(builds.read_bytes(), b"keep me")
        builds.unlink()
        names = set()
        for _ in range(2):
            result = self.invoke(*BUILD, project, "--studio")
            self.assertRegex(result.stdout, r"^Exported builds/gull-[0-9-]+/\n$")
            folder = project / result.stdout.split(maxsplit=1)[1].strip()
            self.assertTrue((folder / "REVIEW.json").is_file())
            self.assertTrue((folder / "bin" / ("gull" + EXT)).is_file())
            names.add(folder)
        self.assertEqual(len(names), 2)
        for line in (result.stdout, failed.stdout):
            self.assertTrue(line.isascii())
            self.assertLess(len(line), 256)
            self.assertNotIn(str(self.work), line)
        self.invoke(*BUILD, project, "--out", self.out, "--studio", ok=False)
        self.assertFalse(self.out.exists())

    def test_relocated_player_matches_project_without_source_or_sdk(self):
        before = self.work / "before.png"
        after = self.work / "after.png"
        (self.project / "models/private.glb").write_bytes(b"unused")
        self.invoke(HOST, "--play-project", self.project, "--capture", before, "--size", "800x450")
        self.invoke(*BUILD, self.project, "--out", self.out)
        self.invoke(*BUILD, self.project, "--out", self.out, ok=False)
        shutil.rmtree(self.project)
        moved = self.out.rename(self.work / "Moved player")
        self.assertEqual(len(list((moved / "project").rglob("*.glb"))), 2)
        self.assertFalse(list(moved.rglob("*.blood")))
        self.assertFalse(list(moved.rglob("private.glb")))
        binary = moved / "bin" / ("gull" + EXT)
        self.invoke(binary, "--capture", after, "--size", "800x450")
        self.assertTrue(before.read_bytes() == after.read_bytes(), "Player changed pixels after relocation")
        report = self.invoke(binary, "--frames", "4", "--mute", "--profile")
        self.assertIn("Profile studio", report.stderr)

        self.invoke(*BUILD, "--verify", moved)
        inventory = json.loads((moved / "REVIEW.json").read_bytes())
        self.assertEqual(inventory["model_rights_review_required"],
                         ["project/models/lighthouse.glb", "project/models/lookout.glb"])
        self.assertNotIn(str(self.work), json.dumps(inventory))
        extra = moved / "extra.txt"
        extra.write_text("unexpected")
        self.invoke(*BUILD, "--verify", moved, ok=False)
        extra.unlink()
        shader = moved / "shaders/history.frag"
        shader.unlink()
        fallback = self.invoke(binary, "--capture", after, "--size", "800x450", "--look", "cinematic",
                               "--quality", "high")
        self.assertIn("History unavailable", fallback.stderr)
        shader.write_bytes((ROOT / "shaders/history.frag").read_bytes()[::-1])
        self.invoke(*BUILD, "--verify", moved, ok=False)
        (moved / "FONT_LICENSE.txt").unlink()
        self.invoke(*BUILD, "--verify", moved, ok=False)

    @unittest.skipUnless((ROOT / "bin" / ("player" + EXT)).is_file(), "needs bin/player")
    def test_a_game_can_ship_the_player_without_c(self):
        refused = self.invoke(*BUILD, self.project, "--out", self.out, "--host", "blood", ok=False)
        self.assertIn("grid projects only", refused.stderr)
        self.assertFalse(self.out.exists())
        game = self.work / "game"
        self.invoke(*PX, "new", game, "--template", "game")
        shots = []
        for host in ("c", "blood"):
            out = self.work / f"with {host}"
            self.invoke(*BUILD, game, "--out", out, "--host", host)
            self.invoke(*BUILD, "--verify", out)
            self.assertFalse(list((out / "shaders").glob("studio*")), "Studio artwork escaped into the player")
            self.assertTrue((out / "FONT_LICENSE.txt").is_file())
            shots.append(self.work / f"{host}.png")
            self.invoke(out / "bin" / ("game" + EXT), "--capture", shots[-1], "--size", "800x450")
        program = (self.work / "with blood/bin" / ("game" + EXT)).read_bytes()
        self.assertTrue(program == (ROOT / "bin" / ("player" + EXT)).read_bytes(), "the export ships another program")
        self.assertTrue(shots[0].read_bytes() == shots[1].read_bytes(), "the two programs draw the game differently")

    @unittest.skipUnless((ROOT / "bin" / ("forge" + EXT)).is_file(), "needs bin/forge")
    def test_a_large_world_goes_along(self):
        """Start the exported game and look for a house that stands only in the world, with each player that is built."""
        game = self.work / "wide"
        self.invoke(*PX, "new", game, "--name", "wide", "--world", "grid", "--template", "wide")
        world = game / "scene.world"
        names = {f"project/scene.world/{p.name}" for p in world.iterdir()}
        self.assertGreater(len(names), 100)

        def red(folder):
            """How many dots of the first picture have the red of a village house."""
            shot = self.work / "shot.png"
            self.invoke(folder / "bin" / ("wide" + EXT), "--capture", shot, "--size", "800x450")
            dots = project_review.rgb(shot.read_bytes(), 800, 450)
            return sum(r > 90 and r > 2 * g and r > 2 * b and g < 70 for r, g, b in zip(dots[::3], dots[1::3], dots[2::3]))
        for host in ("c", "blood"):
            if not (ROOT / "bin" / (player.HOSTS[host] + EXT)).is_file():
                continue
            with self.subTest(host):
                out = self.work / f"wide {host}"
                self.invoke(*BUILD, game, "--out", out, "--host", host)
                self.invoke(*BUILD, "--verify", out)
                listed = json.loads((out / "REVIEW.json").read_bytes())["files"]
                self.assertEqual({n for n in listed if ".world/" in n}, names)
                there = red(out)
                shutil.rmtree(out / "project/scene.world")
                self.assertGreater(there, red(out) + 2000, "the house of the village is not in the picture")

        def refused(words):
            out = self.work / "refused"
            told = self.invoke(*BUILD, game, "--out", out, ok=False).stderr.strip()
            self.assertIn(words, told)
            self.assertEqual(len(told.splitlines()), 1, told)
            self.assertFalse(out.exists())
        # The square farthest from the start: the first picture would never read it.
        far = max((p for p in world.glob("*_*.pxs")), key=lambda p: sum(abs(int(n)) for n in p.stem.split("_")))
        whole = far.read_bytes()
        far.unlink()
        refused(f"{far.name} is missing")
        far.write_bytes(whole.replace(b" 0 ", b" 1 ", 1))
        refused("scene.world/" + far.name)
        far.write_bytes(whole)
        index = (world / "index.pxr").read_bytes()
        (world / "index.pxr").write_bytes(index[:len(index) // 2])
        refused("index.pxr")
        (world / "index.pxr").unlink()
        refused("has no index.pxr")

    def test_grid_stays_empty_and_all_primitives_travel_with_player(self):
        source = self.work / "sandbox"
        self.invoke(*PX, "new", source)
        blank, placed, replay = [self.work / (label + ".png") for label in ("blank", "placed", "replay")]
        live = [HOST, "--play-project", source, "--size", "800x450"]
        self.invoke(*live, "--capture", blank)
        self.invoke(*BUILD, source, "--out", self.out)
        self.assertTrue((self.out / "shaders/stage.frag").is_file())
        self.assertEqual(len(list((self.out / "project/models").glob("*.glb"))), 5)
        help_text = (self.out / "PLAY.txt").read_text()
        self.assertNotIn("G throws", help_text)
        self.assertNotIn("M toggles", help_text)
        self.assertIn("Enter lands", help_text)
        empty = self.out.rename(self.work / "empty grid")
        self.invoke(empty / "bin" / ("sandbox" + EXT), "--capture", replay, "--size", "800x450")
        self.assertTrue(blank.read_bytes() == replay.read_bytes())
        (source / "scene.pxs").write_text("PARALLAX 4\n0 6 0 6" + " -1"*16 +
            "\n0 0 1 0 0 1\n-3 -3 2 0 1 2\n3 -3 3 15 2 3\n3 0 1 0 3 4\n-5 3 1 0 4 5\n")
        self.invoke(*live, "--capture", placed)
        self.assertTrue(blank.read_bytes() != placed.read_bytes(), "Placed primitives did not render")
        self.invoke(*BUILD, source, "--out", self.out)
        shutil.rmtree(source)
        self.invoke(self.out / "bin" / ("sandbox" + EXT), "--capture", replay, "--size", "800x450")
        self.assertTrue(placed.read_bytes() == replay.read_bytes())
        self.invoke(*BUILD, "--verify", self.out)

    def test_cinematic_resolve_repeats_and_respects_quality(self):
        def capture(quality, temporal, mist):
            path = self.work / "result.png"
            result = self.invoke(HOST, "--play-project", self.project, "--quality", quality,
                                 "--temporal", temporal, "--mist", str(mist), "--shot", "hero",
                                 "--size", "800x450", "--look", "cinematic", "--capture", path)
            return path.read_bytes(), result.stderr
        unfiltered, _ = capture("high", "off", 0)
        temporal, info = capture("high", "on", 0)
        if "temporal 8-phase" in info:
            self.assertTrue(unfiltered != temporal, "Viewport accumulation had no effect")
        else:
            self.assertTrue(temporal == unfiltered, "Unavailable jitter must retain the original filter")
        mist, info = capture("high", "on", 35)
        self.assertIn("mist 35 | history 5760000 bytes", info)
        self.assertTrue(mist != temporal, "Volume pass had no effect")
        self.assertTrue(mist == capture("high", "on", 35)[0], "Changing fixed-camera capture")
        self.assertTrue(capture("low", "on", 100)[0] == capture("low", "off", 0)[0])
        with patch.dict(os.environ, PARALLAX_GL41="1"):
            _, info = capture("high", "on", 35)
            self.assertIn("4.1 compat", info)
            self.assertIn("history 5760000 bytes", info)

    def test_tempest_roles_flash_control_and_relocated_player(self):
        coast = self.work / "tempest"
        self.invoke(*PX, "new", coast, "--template", "tempest")
        meta = coast / "parallax.json"
        doc = json.loads(meta.read_bytes())
        spec = doc["tempest"]
        self.assertEqual(doc["world"], "rime")
        self.assertEqual(doc["model"], "models/beacon.glb")
        self.assertFalse((coast / "models/lighthouse.glb").exists())
        self.assertEqual(len(list((coast / "models").glob("*.glb"))), 6)
        for change in ({"bench": 2}, {"keeper": False}, {"glass": 0}, {"beacon": 99}, {"coil": -1}):
            meta.write_text(json.dumps({**doc, "tempest": {**spec, **change}}))
            self.invoke(*BUILD, coast, "--out", self.out, ok=False)
            self.assertFalse(self.out.exists())
        meta.write_text(json.dumps(doc))
        (coast / ".mcp-team.json").write_text("private proposal")
        self.invoke(HOST, "--play-project", coast, "--weather", "101", ok=False)
        self.invoke(HOST, "--salvage-replay", coast, ok=False)
        self.invoke(*BUILD, coast, "--out", self.out)
        self.invoke(*BUILD, self.out, "--verify")
        self.assertEqual(json.loads((self.out / "project/parallax.json").read_bytes())["tempest"], spec)
        self.assertFalse(list(self.out.rglob(".mcp-team.json")))
        self.assertIn("--safe-fx", (self.out / "PLAY.txt").read_text())
        packaged = self.out / "bin" / ("tempest" + EXT)

        def shot(name, *args):
            path = self.work / (name + ".png")
            self.invoke(*args, "--shot", "wide", "--focus-id", "3", "--size", "800x450",
                        "--time", "2", "--capture", path)
            return path.read_bytes()

        live = [HOST, "--play-project", coast]
        safe = shot("safe", *live, "--weather", "100", "--safe-fx")
        self.assertFalse(safe == shot("lightning", *live))
        self.assertFalse(safe == shot("clear", *live, "--weather", "0"))
        shutil.rmtree(coast)
        self.assertTrue(safe == shot("export", packaged, "--safe-fx"))

    def test_salvage_component_and_runtime_are_bounded(self):
        yard = self.work / "yard"
        self.invoke(*PX, "new", yard, "--template", "blank", "--mass", "2", ok=False)
        self.invoke(*PX, "new", yard, "--template", "salvage", "--mass", "6", ok=False)
        self.assertFalse(yard.exists())
        self.invoke(*PX, "new", yard, "--template", "salvage", "--mass", "5")
        meta = yard / "parallax.json"
        doc = json.loads(meta.read_bytes())
        spec = doc["salvage"]
        self.assertEqual(spec["mass"], 5)
        for change in ({"pods": []}, {"pods": [1]}, {"pods": [2, 2]}, {"pods": [99]},
                       {"mass": True}, {"mass": 0}, {"mass": 6}, {"other": "/private/path"}):
            meta.write_text(json.dumps({**doc, "salvage": {**spec, **change}}))
            self.invoke(*BUILD, yard, "--out", self.out, ok=False)
            self.assertFalse(self.out.exists())
        meta.write_text(json.dumps(doc))
        self.invoke(HOST, "--circuit-replay", yard, ok=False)
        self.invoke(*BUILD, yard, "--out", self.out)
        self.assertEqual(json.loads((self.out / "project/parallax.json").read_bytes())["salvage"], spec)
        self.assertIn("E brakes", (self.out / "PLAY.txt").read_text())
        self.invoke(*BUILD, self.out, "--verify")

    def test_invalid_scene_pin_and_paths_never_publish(self):
        meta = self.project / "parallax.json"
        doc = json.loads(meta.read_text())
        for key, value in (("scene", "../escape.pxs"), ("engine_version", "99.0.0"), ("model", "/tmp/missing.glb")):
            meta.write_text(json.dumps({**doc, key: value}))
            self.invoke(*BUILD, self.project, "--out", self.out, ok=False)
            self.assertFalse(self.out.exists())
        meta.write_text(json.dumps(doc))
        (self.project / doc["scene"]).write_text("PARALLAX 3\ntruncated\n")
        self.invoke(*BUILD, self.project, "--out", self.out, ok=False)
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.work.glob(".player-*")))

    def test_full_scene_and_final_asset_render_export_and_reject_overflow(self):
        meta = self.project / "parallax.json"
        doc = json.loads(meta.read_bytes())
        # Import six more files under distinct project-relative names. Use a
        # single large lighthouse at the end and small lookouts on dry Aster
        # sites so the test exercises all eight batches at modest GPU cost.
        source = self.project / doc["second"]
        doc["asset7"] = doc["model"]
        for slot in (0, 2, 3, 4, 5, 6):
            relative = f"models/lookout {slot}.glb"
            shutil.copyfile(source, self.project / relative)
            doc["model" if slot == 0 else f"asset{slot}"] = relative
        scene = self.project / doc["scene"]
        header = "PARALLAX 4\n0 3 8 2147483647" + " -1" * 14 + " 2 0\n"
        rows = "".join(f"{-291 + i % 16 * 4} {1186 + i // 16 * 4} 2 45 {i % 7} {i + 1}\n"
                       for i in range(127))
        rows += "-218 1202 20 0 7 2147483646\n"
        meta.write_text(json.dumps(doc))
        scene.write_text(header + rows)
        image = self.work / "last.png"
        focus = [HOST, "--play-project", self.project, "--size", "800x450", "--capture", image,
                 "--focus-id", "2147483646"]
        self.invoke(*focus)
        original = image.read_bytes()
        scene.write_text(header.replace(" 2 0\n", " 2 10\n") + rows)
        self.invoke(*focus)
        self.assertTrue(image.read_bytes() != original, "Slot H metallic override did not affect pixels")
        scene.write_text(header + rows)
        self.invoke(*BUILD, self.project, "--out", self.out)
        published = self.out / "project"
        self.assertEqual(len(list(published.rglob("*.glb"))), 8)
        self.assertEqual((published / doc["scene"]).read_bytes(), scene.read_bytes())
        self.assertEqual(json.loads((published / "parallax.json").read_bytes())["asset7"], doc["asset7"])
        for extra, contents in [
            ({"asset24": doc["second"]}, header + rows),
            ({}, header + rows + "-218 1202 2 0 0 128\n"),
            ({}, header + rows.replace("20 0 7", "20 0 8")),
        ]:
            meta.write_text(json.dumps({**doc, **extra}))
            scene.write_text(contents)
            image.unlink(missing_ok=True)
            self.invoke(*focus, ok=False)
            self.assertFalse(image.exists())
            rejected = self.work / "rejected"
            self.invoke(*BUILD, self.project, "--out", rejected, ok=False)
            self.assertFalse(rejected.exists())
        meta.write_text(json.dumps(doc))
        scene.write_text(header + rows)
        (self.project / doc["asset7"]).write_bytes(b"not a valid GLB")
        self.assertIn(f"Cannot use project model {doc['asset7']}.", self.invoke(*focus, ok=False).stderr)
        self.assertFalse(list(self.work.glob(".player-*")))

    def test_display_name_and_authoring_extensions(self):
        meta = self.project / "parallax.json"
        doc = json.loads(meta.read_text())
        doc.update(project="North Sea", authoring={"cache": "editor-only"})
        meta.write_text(json.dumps(doc))
        self.invoke(*BUILD, self.project, "--out", self.out)
        self.assertTrue((self.out / "bin" / ("scene_player" + EXT)).is_file())
        published = json.loads((self.out / "project/parallax.json").read_text())
        self.assertEqual(published["project"], "North Sea")
        self.assertNotIn("authoring", published)
        self.assertEqual(json.loads(meta.read_text()), doc)

    def test_source_change_during_gpu_check_cancels_publication(self):
        for relative in ("scene.pxs", "parallax.json", "models/lookout.glb"):
            source = self.project / relative
            original = source.read_bytes()
            before = source.stat()

            def change(*args, **kwargs):
                # Same length and restored mtime, including in-place model edits.
                source.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                os.utime(source, ns=(before.st_atime_ns, before.st_mtime_ns))
                return DRAWN

            with self.subTest(resource=relative), patch.object(player.subprocess, "run", side_effect=change):
                with self.assertRaisesRegex(ValueError, "changed during export"):
                    player.export(self.project, self.out)
                self.assertFalse(self.out.exists())
                self.assertFalse(list(self.work.glob(".player-*")))
            source.write_bytes(original)

    def test_output_race_preserves_competing_empty_directory(self):
        def competing_build(*args, **kwargs):
            self.out.mkdir()
            return DRAWN

        with patch.object(player.subprocess, "run", side_effect=competing_build):
            with self.assertRaises(FileExistsError):
                player.export(self.project, self.out)
        self.assertEqual(list(self.out.iterdir()), [])
        self.assertFalse(list(self.work.glob(".player-*")))

    @unittest.skipUnless(os.name == "posix", "POSIX directory locks")
    def test_cooperating_writer_only_runs_outside_snapshot_and_publish(self):
        run = subprocess.run
        source = player.read_source
        phases = []
        writer = """
import os, fcntl, sys
fd = os.open(sys.argv[1], os.O_RDONLY | os.O_DIRECTORY)
try:
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    print("blocked")
else:
    print("acquired")
"""
        def check_writer():
            probe = run([sys.executable, "-I", "-B", "-c", writer, self.project],
                        capture_output=True, text=True, check=True, timeout=10)
            phases.append(probe.stdout.strip())

        def watched_read(root, relative, *args, **kwargs):
            if relative == "parallax.json":
                check_writer()
            return source(root, relative, *args, **kwargs)

        with patch.object(player, "read_source", side_effect=watched_read), \
             patch.object(player.subprocess, "run", side_effect=lambda *a, **k: check_writer() or DRAWN):
            binary = player.export(self.project)
        self.assertTrue(binary.is_file())
        self.assertEqual(phases, ["blocked", "acquired", "blocked"])


if __name__ == "__main__":
    unittest.main()
