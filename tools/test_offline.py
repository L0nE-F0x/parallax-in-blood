"""Deliver whole releases by file: install, interrupt, fill the disk, collide, damage, go back, and hand out a game.

Everything is real here, the source kit, the compiler and the programs. Only the signing key is made for the test.
Build with make all bin/player bin/survey first. PX_BLOOD_ARCHIVE names the original compiler archive.
"""

import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pack
import px_release as release
from test_px import ARCHIVE, ROOT, make_kit

KILLS = int(os.environ.get("PX_OFFLINE_KILLS", "24"))
READY = (sys.platform.startswith("linux") and ARCHIVE and Path(ARCHIVE).is_file() and shutil.which("openssl")
         and all((ROOT / "bin" / name).is_file() for name in release.STUDIO_BINARIES))


def tree(folder):
    return {p.relative_to(folder).as_posix(): release.sha256_file(p) for p in sorted(folder.rglob("*")) if p.is_file()}


@unittest.skipUnless(READY, "needs Linux, OpenSSL, the built programs and the original compiler archive")
class Offline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="Offline delivery ")
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name).resolve()
        key, cls.public = cls.base / "test-only.pem", cls.base / "verify.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", key], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", cls.public], check=True)
        one, two = cls.base / "one.tar.gz", cls.base / "two.tar.gz"
        with one.open("x+b") as f:
            pack.write_kit(f)
        # The same source once more under the next number.
        release.safe_extract_tar(one, cls.base / "next")
        package = cls.base / "next/parallax/package.blood"
        cls.first = release.sdk_versions(package.parent)[0]
        cls.second = "0.2.0"
        package.write_text(package.read_text().replace(f'"{cls.first}"', f'"{cls.second}"'))
        with tarfile.open(two, "w:gz", compresslevel=1) as tar:
            tar.add(package.parent, "parallax")
        shutil.rmtree(cls.base / "next")
        for kit, name in ((one, cls.first), (two, cls.second)):
            cls.px(ROOT, "bundle", "--kit", kit, "--blood-archive", ARCHIVE, "--sign-key", key, "--with-host", "--with-studio", "--out", cls.base / name)
        key.unlink()
        cls.hub = cls.base / "hub"
        cls.apply(cls.first)
        cls.slot = cls.hub / "engines" / cls.first

    @classmethod
    def px(cls, sdk, *args, ok=True, **how):
        env = {"PATH": os.environ["PATH"], "HOME": str(cls.base), "TMPDIR": str(cls.base), "BLOOD_OFFLINE": "1", "BLOOD_TOOLCHAIN": "local",
               "SDL_VIDEODRIVER": "offscreen", "SDL_AUDIO_DRIVER": "dummy", **{k: v for k, v in os.environ.items() if k.startswith("__")}}
        run = subprocess.run([sys.executable, "-I", "-B", sdk / "tools/px.py", *args], env=env, capture_output=True, text=True, timeout=300, **how)
        if ok and run.returncode:
            raise AssertionError(run.stderr[-1500:])
        return run

    @classmethod
    def order(cls, version, hub):
        return ["update", "--feed", cls.base / version / "parallax-release.json", "--home", hub, "--public-key", cls.public, "--apply"]

    @classmethod
    def apply(cls, version, hub=None, **how):
        return cls.px(ROOT, *cls.order(version, hub or cls.hub), **how)

    def state(self, hub=None):
        return json.loads(((hub or self.hub) / "state.json").read_bytes())

    def left(self, hub=None):
        return [p.name for p in ((hub or self.hub) / "engines").iterdir() if p.name.startswith(".staging")]

    def without(self, version):
        """The home as it was before that version came."""
        state = self.state()
        if state["slots"].pop(version, None):
            state["active"] = self.first
            release.atomic_write_json(self.hub / "state.json", state)
        shutil.rmtree(self.hub / "engines" / version, ignore_errors=True)

    def test_a_killed_installation_never_touches_the_version_in_use(self):
        self.without(self.second)
        before, state = tree(self.slot), (self.hub / "state.json").read_bytes()
        whole = 60.0
        for _ in range(3):  # The first one also waits for the disk.
            begin = time.monotonic()
            self.apply(self.second)
            whole = min(whole, time.monotonic() - begin)
            wanted = tree(self.hub / "engines" / self.second)
            self.without(self.second)
        (self.hub / "state.json").write_bytes(state)
        cut = most = 0
        for n in range(KILLS):
            run = subprocess.Popen([sys.executable, "-I", "-B", ROOT / "tools/px.py", *self.order(self.second, self.hub)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(whole * (n + .5) / KILLS)
            run.send_signal(signal.SIGKILL)
            cut += run.wait() == -signal.SIGKILL
            now = self.state()
            most = max(most, len(self.left()))
            if now["active"] == self.second:
                # It had just finished. Then everything is there.
                self.assertEqual(tree(self.hub / "engines" / self.second), wanted)
                self.without(self.second)
                (self.hub / "state.json").write_bytes(state)
            self.assertEqual((self.hub / "state.json").read_bytes(), state)
            self.assertLessEqual(len(self.left()), 1)
        print(f"killed {cut} of {KILLS} within {whole:.1f} s, at most {most} folder left", file=sys.stderr)
        self.assertGreater(cut, KILLS // 2)
        self.assertEqual(tree(self.slot), before)
        self.assertIn("Update available", self.px(ROOT, *self.order(self.second, self.hub)[:-1]).stdout)
        # The next one simply works and clears up.
        self.apply(self.second)
        self.assertEqual(tree(self.hub / "engines" / self.second), wanted)
        self.assertEqual((self.state()["active"], self.left()), (self.second, []))

    def test_a_full_disk_leaves_everything_as_it_was(self):
        self.without(self.second)
        state = (self.hub / "state.json").read_bytes()
        for most in (4096, 1 << 20, 16 << 20):
            with self.subTest(most=most):
                run = self.apply(self.second, ok=False, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (most, most)))
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertIn("px error", run.stderr)
                self.assertEqual(((self.hub / "state.json").read_bytes(), self.left()), (state, []))
                self.assertFalse((self.hub / "engines" / self.second).exists())

    def test_two_installers_at_once_lose_nothing(self):
        hub = self.base / "two at once"
        runs = [subprocess.Popen([sys.executable, "-I", "-B", ROOT / "tools/px.py", *self.order(v, hub)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) for v in (self.first, self.second)]
        said = [run.communicate(timeout=300)[1] for run in runs]
        self.assertIn(0, [run.returncode for run in runs])
        for run, words in zip(runs, said):
            if run.returncode:
                self.assertIn("Another installation is still working", words)
        for version, run in zip((self.first, self.second), runs):
            if run.returncode:
                self.apply(version, hub)
        self.assertEqual((sorted(self.state(hub)["slots"]), self.left(hub)), ([self.first, self.second], []))
        shutil.rmtree(hub)

    def test_going_back_needs_no_release_file_and_refuses_damaged_programs(self):
        self.apply(self.second)
        files = tree(self.hub / "engines")
        for version in (self.first, self.second):
            (self.base / version).rename(self.base / (version + " gone"))
        try:
            self.assertIn(f"* {self.second}", self.px(ROOT, "use", "--home", self.hub).stdout)
            # Also with the tool of the version that is in use.
            self.px(self.hub / "engines" / self.second, "use", self.first, "--home", self.hub)
            self.assertEqual((self.state()["active"], sorted(self.state()["slots"])), (self.first, [self.first, self.second]))
            self.assertEqual(tree(self.hub / "engines"), files)
            shot = self.base / "back.png"
            subprocess.run([self.slot / "bin/parallax", "--scene", "harbor", "--capture", shot, "--size", "800x450"], cwd=self.base, check=True, capture_output=True,
                           timeout=90, env=dict(os.environ, SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy", HOME=str(self.base)))
            self.assertGreater(shot.stat().st_size, 20000)
            self.px(ROOT, "use", self.second, "--home", self.hub)
            program = self.slot / "bin/parallax"
            good = program.read_bytes()
            program.write_bytes(good[:-1] + bytes([good[-1] ^ 1]))
            self.assertIn("SHA-256 mismatch", self.px(ROOT, "use", self.first, "--home", self.hub, ok=False).stderr)
            program.write_bytes(good)
            self.assertIn("not installed", self.px(ROOT, "use", "9.9.9", "--home", self.hub, ok=False).stderr)
            self.assertEqual(self.state()["active"], self.second)
        finally:
            for version in (self.first, self.second):
                (self.base / (version + " gone")).rename(self.base / version)

    def test_a_project_goes_to_the_next_version_and_back(self):
        self.apply(self.second)
        project = self.base / "meadow"
        self.px(self.slot, "new", project, "--template", "game")
        own = tree(project)
        done = self.px(self.slot, "upgrade-project", project, "--sdk", self.hub / "engines" / self.second).stdout
        self.assertEqual(json.loads((project / "parallax.json").read_bytes())["engine_version"], self.second)
        scene = (project / "scene.pxs").read_bytes()
        self.px(self.slot, "rollback-project", project, "--snapshot", done.split()[-1])
        self.assertEqual({k: v for k, v in tree(project).items() if not k.startswith(".px-history/") and not k.endswith(".bak")}, own)
        self.assertEqual((project / "scene.pxs").read_bytes(), scene)

    def runs(self, project):
        """A win and a loss, played by the agent tools of the installed version, with their plans."""
        found = {}
        for name, style, seed in (("won", "expert", 1), *(("lost", "random", n) for n in range(1, 9))):
            if name in found:
                continue
            asked = [dict(method="initialize", params=dict(protocolVersion="2025-06-18")),
                     dict(method="tools/call", params=dict(name="project_replay", arguments=dict(project=project.name, pilot=style, seed=seed, include_plan=True, include_image=False)))]
            said = subprocess.run([sys.executable, "-I", "-B", self.slot / "tools/parallax_mcp.py"], input="".join(json.dumps(dict(row, jsonrpc="2.0", id=i)) + "\n" for i, row in enumerate(asked)),
                                  env=dict(os.environ, PARALLAX_PROJECTS=str(project.parent)), cwd=self.base, check=True, capture_output=True, text=True, timeout=120).stdout
            answer = json.loads(said.splitlines()[-1])["result"]
            self.assertFalse(answer.get("isError"), answer["content"][0])
            if answer["structuredContent"]["status"] != name:
                continue
            found[name] = dict(answer["structuredContent"], seed=seed)
            (self.base / f"{name}.json").write_text(json.dumps(found[name]["plan"]))
        self.assertEqual(sorted(found), ["lost", "won"])
        print({k: (v["seed"], v["ticks"]) for k, v in found.items()}, file=sys.stderr)
        return found

    def test_an_installed_version_makes_games_with_their_licences_and_no_advertising(self):
        project = self.base / "games/meadow"
        project.parent.mkdir()
        self.px(self.slot, "new", project, "--template", "game")
        clean = {"PATH": os.environ["PATH"], "HOME": str(self.base), "TMPDIR": str(self.base), "SDL_VIDEODRIVER": "offscreen", "SDL_AUDIO_DRIVER": "dummy",
                 **{k: v for k, v in os.environ.items() if k.startswith("__")}}
        runs = self.runs(project)
        for host in ("c", "blood"):
            with self.subTest(host=host):
                out = self.base / f"game-{host}"
                subprocess.run([sys.executable, "-I", "-B", self.slot / "tools/player.py", project, "--out", out, "--host", host], env=clean, check=True, timeout=300,
                               capture_output=True)
                for name in ("THIRD_PARTY_LICENSES.md", "FONT_LICENSE.txt", "IMAGE_LICENSE.txt"):
                    self.assertGreater((out / name).stat().st_size, 200)
                for path in out.rglob("*"):
                    if path.is_file() and path.suffix in (".txt", ".json", ".pxs", ".px"):
                        self.assertNotIn(b"apexforge", path.read_bytes().lower(), path)
                self.assertNotIn("Parallax", (out / "PLAY.txt").read_text())
                # On another computer, without any tool in reach, it wins and loses as it did here.
                away = self.base / f"Somebody else {host}"
                out.rename(away)
                program = next(p for p in (away / "bin").iterdir() if p.name.startswith("meadow"))
                for name, run in runs.items():
                    film = self.base / f"film {host} {name}"
                    film.mkdir()
                    told = json.loads(subprocess.run([program, "--game-replay", "--plan", self.base / f"{name}.json", "--frames", "end", "--out", film, "--size", "800x450",
                                                      "--seed", str(run["seed"])], env={**clean, "PATH": "/nowhere"}, cwd=self.base, check=True, timeout=120, capture_output=True).stdout)
                    self.assertEqual((told["frames"][-1]["digest"], told["frames"][-1]["tick"]), (run["digest"], run["ticks"]))
        page = self.base / "game.html"
        self.px(self.slot, "web", project, "--out", page)
        text = page.read_text(encoding="utf-8").lower()
        self.assertNotIn("apexforge", text)
        self.assertIn("open font license", text)


if __name__ == "__main__":
    unittest.main()
