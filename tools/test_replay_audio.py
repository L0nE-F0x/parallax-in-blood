"""End-to-end native replay effects, with no window, player or audio device."""
import array
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import game_tools
import observe
import project_mcp as pm
import replay_audio
import sounds
from test_game_mcp import SDK, GameCase

APP = SDK / "bin" / ("parallax" + pm.EXT)


def pulse(delay=240, length=24000, value=24000):
    """A short test pulse after a known number of silent frames."""
    data = array.array("h", [0] * delay + [value] * 72 + [0] * (length - delay - 72))
    if sys.byteorder == "big":
        data.byteswap()
    return sounds.header(24000, 1, len(data) * 2) + data.tobytes()


def tone(hertz, length=24000):
    data = array.array("h", [round(12000 * math.sin(2 * math.pi * hertz * i / 24000)) for i in range(length)])
    if sys.byteorder == "big":
        data.byteswap()
    return sounds.header(24000, 1, len(data) * 2) + data.tobytes()


@unittest.skipUnless(APP.is_file(), "Build the desktop SDK")
class Preview(GameCase):
    def setUp(self):
        super().setUp()
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, SDL_AUDIODRIVER="invalid", SDL_VIDEODRIVER="invalid"))
        self.game = pm.Project(self.root)
        self.game.scene.game.settings["music"] = "none"  # these tests measure single sounds
        self.path = self.folder / "inputs.json"

    def sound(self, ident, kind="effect", volume=100, raw=None):
        if raw is None:
            raw = pulse()
        rel = sounds.path_for(f"Click {ident}", raw, "wav")
        row = dict(id=ident, name=f"Click {ident}", file=rel, volume=volume, kind=kind)
        file = self.root / rel
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(raw)
        self.game.sounds.append(row)
        return file

    def stage(self, *operations, steps=None, seed=1):
        if operations:
            self.game.scene.apply(operations, len(self.game.slots))
        self.payload, _ = game_tools.pack(SDK, self.game, self.folder)
        self.path.write_text(json.dumps({"steps": steps or [dict(ticks=240)]}))
        self.seed = seed
        self.truth = game_tools.act(SDK, self.game, "replay", *pm.world_module().folders(self.game), self.payload, self.path, "--seed", seed)

    def hear(self, start=0, ticks=120, **options):
        return replay_audio.preview(SDK, self.game, {"from": start, "ticks": ticks, **options},
                                    self.payload, self.path, self.seed, self.truth)

    def hazard(self):
        self.stage(dict(op="edit", id=5, name="Thorns", x=0, z=8),
                   dict(op="component", id=5, role="hazard", motion="still", value=1, lift=0), seed=33)

    def test_builtin_cue_and_imported_effect_share_the_tick_and_digest(self):
        original = self.scene.read_bytes()
        self.sound(7)
        self.hazard()
        native, impact = self.hear()
        self.assertEqual((native["digest"], native["run_ticks"]), (self.truth["digest"], 240))
        self.assertGreater(native["peak_pcm"], 0)
        self.assertEqual(native["files"]["rms"], 0)
        self.assertGreater(native["builtin"]["rms"], 0)
        self.assertEqual(native["overlap_ticks"], 0)
        self.assertEqual(native["sha256"], hashlib.sha256(impact).hexdigest())
        hit = native["events"][0]
        self.assertEqual((hit["event"], hit["id"], hit["tick"], hit["name"]), ("hit", 5, 1, "Thorns"))
        self.assertEqual((hit["frame"], hit["mix_frame"], hit["result"]), (400, 512, "builtin"))
        self.assertEqual((native, impact), self.hear())
        self.game.cues["hit"] = 7
        bound, file = self.hear(cue="hit")
        self.assertEqual(bound["digest"], native["digest"])
        self.assertNotEqual(impact, file)
        # The hard edge of the test pulse rings for half a millisecond, as any band-limited sound does.
        self.assertIn(bound["onset_frame"], range(960, 993))
        self.assertIn(bound["peak_frame"], range(990, 1000))
        self.assertEqual(bound["onset_tick"], 2)
        self.assertTrue(8400 <= bound["peak_pcm"] < 9700, bound["peak_pcm"])
        self.assertEqual(bound["stereo"][0], bound["stereo"][1])
        self.assertEqual(bound["builtin"]["rms"], 0)
        self.assertGreater(bound["files"]["rms"], 0)
        self.assertEqual(bound["events"][0]["sound_name"], "Click 7")
        self.assertEqual(self.scene.read_bytes(), original)

    def test_staged_edit_keeps_the_original_verified_sound_without_copying_the_library(self):
        original = self.sound(7)
        self.meta.write_text(json.dumps({**self.game.doc, "sounds": self.game.sounds, "cues": {"hit":7}}))
        source = pm.Project(self.root)
        folder = self.folder / "staged"
        source.stage(folder)
        self.assertFalse((folder / "sounds").exists())
        self.game = pm.Project(folder)
        self.hazard()
        heard, _ = replay_audio.preview(SDK, self.game, {}, self.payload, self.path, self.seed, self.truth,
                                        sound_root=source.root)
        event = heard["events"][0]
        self.assertEqual((event["name"], event["sound_name"], event["result"]), ("Thorns", "Click 7", "effect"))
        self.assertEqual(pm.Project(self.root).revision, source.revision)
        self.assertFalse((folder / "sounds").exists())
        original.write_bytes(pulse(value=3000))
        with self.assertRaisesRegex(ValueError, "changed"):
            replay_audio.preview(SDK, self.game, {}, self.payload, self.path, self.seed, self.truth,
                                 sound_root=source.root)

    def test_pre_roll_pages_match_even_at_an_unaligned_start_and_after_the_game(self):
        self.stage(dict(op="rule", index=0, event="time", count=4, action="lose"))
        full, data = self.hear(ticks=180)
        self.assertEqual(full["run_ticks"], 48)
        self.assertEqual(full["events"][-1]["event"], "lose")
        for start in (0, 11, 47, 48):
            report, piece = self.hear(start, ticks=88)
            self.assertEqual(report["digest"], full["digest"])
            self.assertEqual(piece[44:], data[44+start*1600:44+(start+88)*1600])
        with self.assertRaisesRegex(ValueError, "last tick is 48"):
            self.hear(49)

    def test_silence_diagnostics_and_unavailable_fallback(self):
        file = self.sound(3)
        self.hazard()
        plain, hit = self.hear()
        self.game.cues["hit"] = 0
        muted, zero = self.hear()
        self.assertTrue(muted["silent"])
        self.assertEqual(muted["muted"], 1)
        self.assertEqual(muted["events"][0]["result"], "muted")
        none, absent = self.hear(cue="jump")
        self.assertEqual(none["requests"], 0)
        self.assertEqual(absent, zero)
        self.assertNotEqual(none["silence"], muted["silence"])
        self.game.cues["hit"] = 3
        self.game.sounds[0]["volume"] = 0
        quiet, off = self.hear()
        self.assertEqual(quiet["events"][0]["result"], "zero_volume")
        self.assertEqual(off, zero)
        file.unlink()
        fallback, heard = self.hear()
        self.assertEqual(fallback["events"][0]["result"], "fallback")
        self.assertEqual(fallback["unavailable"], 1)
        self.assertEqual(heard, hit)
        self.assertEqual(fallback["digest"], plain["digest"])

    def test_pressure_is_visible_even_when_the_event_queue_is_full(self):
        self.stage(*(dict(op="rule", index=i, event="start", action="say", text=2) for i in range(33)))
        result, _ = self.hear()
        self.assertEqual((result["requests"], result["full_event_ticks"]), (32, 1))
        self.assertEqual((len(result["events"]), result["events_more"]), (24, 8))
        self.assertEqual(result["layers_dropped"], 40)
        self.assertEqual(result["events"][-1]["layers_dropped"], 2)
        self.assertNotIn("id", result["events"][0])
        self.assertEqual(result["events"][0]["message"], self.game.scene.game.texts[2])
        self.assertGreater(result["peak_pcm"], 0)
        other = observe.inspect_replay(SDK, self.game, {"from":1}, self.payload, self.path, self.seed, self.truth)
        self.assertEqual(other["rows"][0]["events"][0]["cue"], "message")

    def test_a_limiter_holds_the_sum_after_combining_the_two_stages(self):
        # Only the simultaneous built-in and file outputs can exceed full
        # scale here. The test signal is a constant, bounded metering pulse.
        raw = sounds.header(24000, 1, 12000) + bytes((255, 127)) * 6000
        self.sound(1, raw=raw)
        self.stage(*(dict(op="rule", index=i, event="start", action="play", value=1) for i in range(16)),
                   *(dict(op="rule", index=i, event="start", action="say", text=2) for i in range(16,28)))
        report, _ = self.hear()
        self.assertGreater(report["peak_before_limit"], 1)
        self.assertLessEqual(report["peak_pcm"], 31130)  # 0.95 of full scale, however loud it gets.
        self.assertLess(report["limited_db"], -3)
        self.assertGreater(report["limited_blocks"], 0)
        self.assertIn(report["first_limited_tick"], range(1, 30))
        self.assertGreater(report["overlap_ticks"], 0)
        self.assertGreater(report["builtin"]["quiet_ticks"], 0)
        tick = report["builtin"]["first_quiet_tick"]
        self.assertGreaterEqual(tick, 1)
        # Reconstruct the same overlap in a one-tick page. No reallocation
        # of voices and no dependence on the chosen page boundaries.
        short, _ = self.hear(tick, ticks=1)
        self.assertEqual(short["builtin"]["first_quiet_tick"], tick)
        self.assertEqual(short["overlap_ticks"], 1)
        isolated, _ = self.hear(cue="message")
        self.assertEqual((isolated["limited_db"], isolated["limited_blocks"]), (0, 0))
        self.assertLess(isolated["peak_before_limit"], 1)

    def test_prefix_cost_rejects_work_before_returning_a_partial_clip(self):
        for i in range(6):
            self.sound(i + 1)
        self.stage(*(dict(op="rule", index=i, event="start", action="loop", value=i + 1) for i in range(6)),
                   steps=[dict(ticks=72000)])
        with self.assertRaisesRegex(ValueError, "earlier start"):
            self.hear(71900)
        report, _ = self.hear(31900, cue="hit")
        self.assertTrue(report["silent"])

    def test_the_full_mix_has_music_beds_and_says_who_covers_the_voice(self):
        self.sound(1, "music", raw=tone(300, 72000))
        self.sound(2, "voice", volume=50, raw=tone(1000, 24000))
        self.stage(dict(op="game", soundtrack=1), dict(op="room", space="wood", wind=60, duck=100),
                   dict(op="rule", index=0, event="start", action="play", value=2), steps=[dict(ticks=600)])
        full, wav = self.hear(12, 240)
        self.assertTrue(full["music"])
        self.assertLess(full["parts"]["ambience"], full["parts"]["music"])
        self.assertGreater(full["voice_blocks"], 80)
        self.assertEqual((full["voice_covered"], full["first_covered_tick"]), (full["voice_blocks"], 12))
        self.game.scene.apply([dict(op="room", duck=20)], len(self.game.slots))
        self.payload, _ = game_tools.pack(SDK, self.game, self.folder)
        low, _ = self.hear(60, 120)
        self.assertEqual(low["voice_covered"], 0)
        self.assertLess(low["parts"]["music"], full["parts"]["music"] - 6)
        alone, _ = self.hear(12, 240, cue="hit")
        self.assertTrue(alone["silent"])
        self.assertEqual(set(alone["parts"].values()), {None})
        # The composed music, and the menu that lies over the end of a run.
        self.game.scene.apply([dict(op="game", soundtrack=0, music="calm"), dict(op="room", wind=0)], len(self.game.slots))
        self.payload, _ = game_tools.pack(SDK, self.game, self.folder)
        self.assertTrue(self.hear(480, 120)[0]["music"])

    def test_a_large_world_is_heard_too_and_a_changed_one_is_refused(self):
        self.patch(dict(op="add", x=100, z=100, height=2, yaw=0), large_world=True)
        self.game = pm.Project(self.root)
        self.sound(1, raw=tone(500))
        self.stage(dict(op="rule", index=0, event="start", action="loop", value=1), steps=[dict(ticks=240, x=100)])
        self.assertTrue(pm.world_module().in_game(self.game))
        heard, _ = self.hear(120, 120)
        self.assertGreater(heard["parts"]["effects"], -30)
        index = next(self.root.glob("*.world")) / "index.pxr"
        index.write_bytes(index.read_bytes().replace(b"\n", b"\n\n", 1))
        with self.assertRaises(ValueError):
            self.hear(120, 120)

    def test_voices_interrupt_and_oldest_effect_fades_at_capacity(self):
        self.sound(1)
        self.sound(2, "voice")
        self.sound(3, "voice")
        for ident in range(4, 8):
            self.sound(ident)
        self.stage(*(dict(op="rule", index=i, event="start", action="play", value=(1, 4, 5, 6, 7)[i % 5]) for i in range(17)),
                   dict(op="rule", index=17, event="time", count=1, action="play", value=2),
                   dict(op="rule", index=18, event="time", count=2, action="play", value=3))
        report, _ = self.hear()
        self.assertEqual(report["effects_replaced"], 2)
        self.assertEqual(report["voices_interrupted"], 1)
        self.assertEqual(report["events"][16]["replaced_effect"], 1)
        self.assertEqual(report["events"][-1]["interrupted_voice"], 2)
        self.assertEqual(report["events"][-1]["tick"], 24)

    def test_only_four_equal_effects_sound_at_once(self):
        self.sound(1)
        self.stage(*(dict(op="rule", index=i, event="start", action="play", value=1) for i in range(6)))
        report, _ = self.hear()
        self.assertEqual(report["effects_replaced"], 2)

    def test_distance_and_walls_of_a_placed_sound(self):
        self.sound(1, raw=tone(4000))
        self.game.sounds[0].update(near=10, far=100)
        me = next(i for i, c in self.game.scene.game.components.items() if c["role"] == "player")
        here = next(p for p in self.game.scene.instances if p["id"] == me)
        far = [dict(op="edit", id=6, x=here["x"] + 20, z=here["z"]), dict(op="edit", id=5, x=here["x"] + 10, z=here["z"] + 30, height=4),
               dict(op="component", id=5, role="wall"), dict(op="rule", index=0, event="start", action="play", value=1, object=6)]
        self.stage(*far)
        clear, _ = self.hear()
        self.assertAlmostEqual(clear["events"][0]["gain_by_distance"], ((100 - 20) / 90) ** 2, delta=.03)
        self.assertNotIn("behind_walls", clear["events"][0])
        self.stage(dict(op="edit", id=5, z=here["z"]))
        wall, _ = self.hear()
        self.assertGreater(wall["events"][0]["behind_walls"], .5)
        self.assertLess(wall["stereo"][0]["rms_pcm"], clear["stereo"][0]["rms_pcm"] * .5)
        self.stage(dict(op="room", walls=0, space="hall"))
        hall, _ = self.hear()
        self.assertNotIn("behind_walls", hall["events"][0])
        self.assertGreater(hall["stereo"][0]["rms_pcm"], clear["stereo"][0]["rms_pcm"])
        self.assertEqual(hall["digest"], wall["digest"])  # A room is only heard.

    def test_loop_ends_and_position_affects_the_rule_sound(self):
        self.sound(1)
        self.stage(dict(op="rule", index=0, event="start", action="loop", value=1, object=6),
                   dict(op="rule", index=1, event="start", action="play", value=1, object=2),
                   dict(op="rule", index=2, event="time", count=1, action="stop", value=1))
        report, _ = self.hear()
        at, looped, stop, end = report["events"]
        self.assertEqual(at["event"], "play_at")
        self.assertLess(at["gain_by_distance"], 1)
        self.assertLess(at["at"]["x"], 0)
        self.assertLess(at["pan"], 0)
        self.assertGreater(report["stereo"][0]["rms_pcm"], report["stereo"][1]["rms_pcm"])
        self.assertEqual((looped["event"], looped["id"], looped["name"]), ("loop", 6, "Goal"))
        self.assertEqual((stop["event"], end["event"], end["tick"]), ("stop", "loop_end", 12))
        silent, _ = self.hear(60)
        self.assertTrue(silent["silent"])

    def test_a_spoken_line_is_heard_from_its_speaker(self):
        self.sound(4, "voice", raw=tone(440))
        self.stage(dict(op="acting", index=0, who=6, at=2, does="say", sound=4), dict(op="component", id=6, role="scenery"))
        report, _ = self.hear()
        said = report["events"][0]
        self.assertEqual((said["event"], said["tick"], said["sound_name"]), ("play_at", 24, "Click 4"))
        self.assertGreater(report["files"]["rms"], 0)
        self.assertLess(said["gain_by_distance"], 1)

    def test_deferred_request_and_carried_voice(self):
        self.stage(steps=[dict(ticks=3), dict(ticks=1,dash=True), dict(ticks=120)])
        short, _ = self.hear(4, ticks=1)
        self.assertTrue(short["silent"])
        self.assertEqual(short["deferred"], 1)
        self.assertEqual(short["events"][0]["mix_frame"], 448)
        rest, _ = self.hear(5, ticks=8)
        self.assertGreater(rest["carried_voices"], 0)
        self.assertGreater(rest["peak_pcm"], 0)
        both, _ = self.hear(4, ticks=9)
        self.assertEqual(rest["peak_pcm"], both["peak_pcm"])

    def test_reject_stale_inputs_missing_sizes_and_redirected_files(self):
        file = self.sound(7)
        self.game.cues["hit"] = 7
        self.hazard()
        for opts in ({"start":-1}, {"start":10**30}, {"ticks":False}, {"ticks":361}, {"ticks":0}, {"cue":"other"}, {"path":"bad"}, {"sound_root":"bad"}):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.hear(**opts)
        digest = self.truth["digest"]
        self.truth["digest"] = "0123456789abcdef"
        with self.assertRaisesRegex(ValueError, "disagrees"):
            self.hear()
        self.truth["digest"] = digest
        with patch.object(replay_audio, "BUDGET", file.stat().st_size - 1), patch.object(pm, "read", side_effect=AssertionError), self.assertRaisesRegex(ValueError, "32 MiB"):
            self.hear()
        file.write_bytes(pulse(value=3000))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.hear()
        other = file.rename(self.root / "original.wav")
        file.symlink_to(other)
        with self.assertRaises(ValueError):
            self.hear()
        # Isolating an unrelated cue never opens the bad import.
        quiet, _ = self.hear(cue="collect")
        self.assertTrue(quiet["silent"])

    def test_helper_refuses_changed_media_and_old_preview(self):
        self.hazard()
        report, wav = self.hear()
        for bad in (b"junk", json.dumps(report).encode()+b"\n"+wav[:-4],
                    json.dumps({**report,"stereo":[]}).encode()+b"\n"+wav,
                    json.dumps({**report,"overlap_ticks":121}).encode()+b"\n"+wav,
                    json.dumps({**report,"first_limited_tick":0}).encode()+b"\n"+wav,
                    json.dumps({**report,"peak_pcm":1}).encode()+b"\n"+wav):
            result = subprocess.CompletedProcess([],0,bad,b"")
            with patch.object(replay_audio.subprocess, "run", return_value=result), self.assertRaisesRegex(ValueError, "disagrees"):
                self.hear()

    def test_invalid_cli_options_and_packaged_export_cannot_call_the_entry(self):
        self.stage()
        folder = self.folder / "stage"
        folder.mkdir()
        for name, source in (("game.bin", self.payload), ("plan.json", self.path)):
            shutil.copyfile(source, folder/name)
        (folder/"parallax.json").write_text("{}")
        cmd = ["--replay-audio", folder, "1", "0", "120", "all"]
        data = subprocess.run([APP,*cmd],capture_output=True,check=True)
        self.assertEqual(len(data.stdout.partition(b"\n")[2]), 192044)
        for i, value in ((2,"-1"),(2,"4294967296"),(3,"72001"),(4,"9999999999999999999999"),(4,"0"),(5,"unknown")):
            args = cmd.copy()
            args[i] = value
            run = subprocess.run([APP,*args],capture_output=True)
            self.assertEqual((run.returncode,run.stdout),(2,b""))
        player = self.folder / "bin"
        player.mkdir()
        target = player / APP.name
        shutil.copy2(APP, target)
        (player/"player.px").write_text("PARALLAX PLAYER 1\n")
        run = subprocess.run([target,*cmd],capture_output=True)
        self.assertEqual((run.returncode, run.stdout), (2,b""))


if __name__ == "__main__":
    unittest.main()
