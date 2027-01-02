"""The live player meets a newer save, or the end of another run, while playing."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_play_flow as flow


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux SDL offscreen integration")
class SaveConflict(unittest.TestCase):
    setUpClass = classmethod(flow.PlayFlow.setUpClass.__func__)
    play, saves = flow.PlayFlow.play, flow.PlayFlow.saves
    manifest, three_levels = flow.PlayFlow.manifest, flow.PlayFlow.three_levels

    def setUp(self):
        flow.PlayFlow.setUp(self)
        self.next = self.scratch / "staged"

    def run_player(self, keys):
        self.play("--play-project", "wait 3\nexpect menu 1\n" + keys + "quit\nwait 3\n", size="800x450")

    def location(self):
        save, = self.saves()
        # The swap/lose fixture accepts 63 bytes for the target. Give it
        # a short name for the temporary save directory beside this project.
        short = self.scratch / "slot"
        short.symlink_to(save.parent, target_is_directory=True)
        self.addCleanup(short.unlink)
        return save, "../slot/" + save.name

    def test_an_older_window_cannot_replace_or_remove_another_windows_run(self):
        # Both saves come from a real player of this exact project.
        self.run_player("key Return\nwait 20\n")
        save, path = self.location()
        early = save.read_bytes()
        self.run_player("key Return\nwait 50\n")
        later = save.read_bytes()
        self.assertGreater(int.from_bytes(later[40:44], "little"), int.from_bytes(early[40:44], "little"))
        # A concurrent player saves after we start or continue, before
        # a quit, a forced restart or a win. Only the newer run may stay.
        for start, choose, end in [(None, "", ""), (early, "", ""), (early, "key Down\nwait 1\n", "wait 50\n"),
                                   (early, "", "key R\nwait 5\n"), (early, "", "down W\nuntil menu 3\nup W\n")]:
            with self.subTest(has_save=bool(start), new_run=bool(choose), ending=end):
                if start is None:
                    save.unlink()
                else:
                    save.write_bytes(start)
                self.next.write_bytes(later)
                self.run_player(f"expect saved {int(bool(start))}\n{choose}key Return\nwait 5\nswap {path}\n{end}")
                self.assertTrue(save.exists(), "winning the older run removed the newer one")
                self.assertTrue(save.read_bytes() == later, "leaving an older run replaced a newer one")
        # A competing win removed the save. Closing our old window must
        # not bring it back.
        save.write_bytes(later)
        self.run_player(f"key Return\nwait 5\nlose {path}\n")
        self.assertFalse(save.exists())

    def test_a_replacement_link_stays_untouched(self):
        self.run_player("key Return\nwait 10\n")
        save, path = self.location()
        other = self.scratch / "outside.pxsave"
        original = save.read_bytes()
        other.write_bytes(original)
        self.next.symlink_to(other)
        self.run_player(f"key Return\nwait 5\nswap {path}\n")
        self.assertTrue(save.is_symlink())
        self.assertEqual(other.read_bytes(), original)

    def test_continue_tracks_the_revision_it_loaded_and_can_still_save(self):
        self.run_player("key Return\nwait 20\n")
        save, path = self.location()
        early = save.read_bytes()
        self.run_player("key Return\nwait 50\n")
        later = save.read_bytes()
        save.write_bytes(early)
        self.next.write_bytes(later)
        self.run_player(f"expect saved 1\nswap {path}\nkey Return\nwait 20\n")
        self.assertGreater(int.from_bytes(save.read_bytes()[40:44], "little"), int.from_bytes(later[40:44], "little"))

    def test_level_card_cannot_replace_another_runs_progress(self):
        self.three_levels()
        self.run_player("key Return\nwait 20\n")
        save, path = self.location()
        early = save.read_bytes()
        self.run_player("key Return\nwait 30\n")
        later = save.read_bytes()
        save.write_bytes(early)
        self.next.write_bytes(later)
        notice = "Save changed or unreadable. Saving is off. Reopen the game."
        self.run_player(f"key Return\nwait 5\nswap {path}\ndown W\nuntil menu 5\nup W\nwait 40\n"
                        f"shot conflict-card\nhud 4 {notice}\nkey Return\nwait 3\nexpect level 2\n"
                        f"shot conflict-hud\nhud 5 {notice}\nkey Escape\nwait 14\nexpect menu 2\n"
                        f"shot conflict-pause\nhud 4 {notice}\nkey R\nwait 5\nhud 5 {notice}\n")
        self.assertTrue(save.read_bytes() == later, "an older window stored level two over a newer run")

    def test_level_card_only_reports_retry_until_it_succeeds(self):
        self.three_levels()
        self.run_player("key Return\nwait 20\n")
        save, _ = self.location()
        old = save.read_bytes()
        self.run_player("key Return\nwait 5\nlock ../slot\ndown W\nuntil menu 5\nup W\nwait 40\n"
                        "shot retry-card\nhud 4 Progress not saved yet. Retrying.\nunlock\nwait 4\n"
                        "shot saved-card\nhud 4\nat 400 302\nwait 5\nexpect menu 0\nexpect level 2\n")
        self.assertNotEqual(save.read_bytes(), old)

    def test_termination_while_paused_preserves_the_edit_that_could_not_be_drafted(self):
        log = self.play("--project", "wait 5\nlock .\nclick 301\nwait 2\nkey Left\nwait 4\nexpect dirty 1\n"
                        "expect draft 0\nkey F5\nwait 5\nexpect playing 1\ndown W\nwait 15\nup W\n"
                        "key Escape\nwait 14\nexpect menu 2\nhud 4\nterminate\nwait 5\n", size="800x450")
        self.assertFalse((self.project / ".parallax-draft").exists())
        emergency, = self.project.glob(".parallax-emergency-*")
        self.assertIn(emergency.name, log)
        moved = flow.SCENE.replace("0 -4 1 0 1 2 Gem", "-1 -4 1 0 1 2 Gem")
        self.assertTrue(emergency.read_text().endswith(flow.SCENE + moved))
        (self.project / ".parallax-draft").write_bytes(emergency.read_bytes())
        self.play("--project", "wait 5\nkey F10\nwait 4\nexpect dirty 1\nctrl S\nwait 5\nquit\nwait 4\n")
        self.assertEqual((self.project / "scene.pxs").read_text(), moved)

    def test_discard_can_be_retried_after_a_busy_lock(self):
        self.play("--project", "wait 5\nclick 301\nwait 2\nkey Left\nwait 4\nexpect draft 1\nlock .\n"
                  "quit\nwait 3\nclick 232\nwait 5\nexpect dirty 1\nexpect draft 1\nshot discard-busy\n"
                  "unlock\nquit\nwait 4\nclick 232\nwait 3\n", size="800x450")
        self.assertFalse((self.project / ".parallax-draft").exists())
        self.assertEqual((self.project / "scene.pxs").read_text(), flow.SCENE)


if __name__ == "__main__":
    unittest.main()
