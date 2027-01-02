"""Review a rebased proposal through the real editor and its trusted SDK child."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_studio_flow import ROOT, BLOOD, copy_runtime
import parallax_mcp as m
import team


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux offscreen fixture")
class TeamFlow(unittest.TestCase):
    def test_compare_dirty_guard_approve_reload(self):
        with tempfile.TemporaryDirectory(prefix="team flow ") as folder:
            tmp = Path(folder).resolve()
            app, library = tmp / "parallax", tmp / "Team library"
            library.mkdir()
            copy_runtime(app)
            for name in ("player.py", "team.py", "project_mcp.py", "parallax_mcp.py", "project_review.py"):
                shutil.copyfile(ROOT / "tools" / name, app / "tools" / name)
            shutil.copyfile(ROOT / "tools/test_team_flow.c", app / "tools/test_studio_flow.c")
            with (app / "graphics/studio.c").open("a") as source:
                source.write("""
int team_drag(int release) {
    if(!release && px_studio_click(761)!=0) return -1;
    if(s.handle!=2) return -1;
    int w,h;
    if(!SDL_GetWindowSize(s.window,&w,&h)) return -1;
    float x=s.start_x*w/s.w, y=(s.start_y-76)*h/s.h;
    SDL_Event e=release?(SDL_Event){.button={.type=SDL_EVENT_MOUSE_BUTTON_UP,
        .button=SDL_BUTTON_LEFT,.x=x,.y=y}}:(SDL_Event){.motion={.type=SDL_EVENT_MOUSE_MOTION,.x=x,.y=y}};
    return SDL_PushEvent(&e)?0:-1;
}
int team_test_focus(void) { return board.drawn; }
int team_test_draft(void) { return draft_ready(); }
int team_test_state(void) {
    if(s.pending==QUIT) return 9;
    if(!board.open) return s.handle?6:s.dirty?(s.undo==1?7:8):0;
    if(board.process) return 1;
    if(!board.valid) {
        fprintf(stderr,"Review | %s\\n",board.message);
        return strstr(board.message,"No proposals") ? 5 : -1;
    }
    if(board.conflict || strcmp(board.status,"rebased") || !board.image[2]) return -1;
    return board.pane+2;
}
""")
            (app / "bin").mkdir()
            binary = app / "bin/flow"
            env = dict(PARALLAX_PROJECTS=str(library), SDL_VIDEODRIVER="offscreen",
                       SDL_AUDIO_DRIVER="dummy", PARALLAX_PYTHON=sys.executable, HOME=str(tmp),
                       BLOOD_NO_VERDICT_CACHE="1", BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1",
                       BLOOD_CACHE_DIR=str(tmp / "blood"), XDG_CACHE_HOME=str(tmp / "cache"),
                       __GL_SHADER_DISK_CACHE_PATH=str(tmp), TMPDIR=str(tmp))
            for name in ("parallax", "forge", "survey"):
                shutil.copy2(ROOT / "bin" / name, app / "bin" / name)
            with patch.dict(os.environ, env):
                os.environ.pop("PARALLAX_PROPOSALS_ONLY", None)
                os.environ.pop("PX_TEAM_KEYS", None)
                subprocess.run([BLOOD, "build", "--release", "parallax.main", "-o", binary],
                               cwd=app, timeout=180, check=True)
                server = m.Server()
                server.handle({"jsonrpc": "2.0", "method": "initialize", "id": 1})

                def call(tool, project="Bay", **args):
                    response = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                        "params": {"name": "project_" + tool, "arguments": dict(project=project, **args)}})
                    self.assertFalse(response["result"].get("isError"), response.get("error"))
                    return response["result"]["structuredContent"]

                revision = call("create", template="harbor", world="rime")["revision"]
                call("propose", revision=revision, author="Scenery",
                     task="Raise the lookout above the fjord", shot="wide", focus_id=1,
                     operations=[dict(op="edit", id=2, height=28, yaw=340)])
                call("patch", revision=revision, operations=[dict(op="edit", id=1, yaw=52)])
                result = subprocess.run([binary, "--project", library / "Bay", "--quality", "low",
                    "--mute", "--fps", "60"], cwd=app,
                    capture_output=True, text=True, timeout=120)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Reloaded scene", result.stderr)
                rows = (library / "Bay/scene.pxs").read_text().splitlines()
                self.assertEqual(rows[2].split()[3], "52")
                self.assertEqual(rows[3].split()[2:4], ["28", "340"])
                self.assertEqual(len({(app / (k+".png")).read_bytes()
                                      for k in ("saved", "proposed", "difference")}), 3)

                # Another creator's edit appears after the panel has rendered.
                # The final lock must cover the last check, before any journal
                # or snapshot is written. Ordinary review remains available.
                project = library / "Keys"
                revision = call("create", "Keys", template="harbor", world="rime")["revision"]
                token = call("propose", "Keys", revision=revision, author="Scenery",
                             task="Raise the lookout above the fjord", shot="wide", focus_id=1,
                             operations=[dict(op="edit", id=2, height=28, yaw=340)])["token"]
                call("patch", "Keys", revision=revision, operations=[dict(op="edit", id=1, yaw=52)])
                current = call("inspect", "Keys")["revision"]
                saved = (project / "scene.pxs").read_bytes()
                draft = project / ".parallax-draft"
                prepare = team.prepare

                def interrupted(*args, **kwargs):
                    candidate = prepare(*args, **kwargs)
                    draft.write_bytes(b"interrupted draft")
                    return candidate

                with patch.object(team, "prepare", side_effect=interrupted):
                    with self.assertRaisesRegex(ValueError, "Level 1 has a draft"):
                        team.command([str(project), "approve", token, current, "--panel", "1"])
                self.assertEqual(draft.read_bytes(), b"interrupted draft")
                self.assertEqual((project / "scene.pxs").read_bytes(), saved)
                self.assertEqual(call("proposals", "Keys")["pending"][0]["token"], token)
                draft.unlink()

                # Leave a genuine draft on a crash, inspect the disabled action,
                # recover and undo. Only deliberate keyboard approval may apply.
                for mode, status in (("interrupt", 9), ("keys", 0)):
                    result = subprocess.run([binary, "--project", project, "--quality", "low",
                        "--mute", "--fps", "60"], cwd=app, env=dict(os.environ, PX_TEAM_KEYS=mode),
                        capture_output=True, text=True, timeout=120)
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertEqual(draft.exists(), mode == "interrupt")
                self.assertIn("Recovered unsaved edits", result.stderr)
                self.assertIn("Reloaded scene", result.stderr)
                self.assertEqual((project / "scene.pxs").read_text().splitlines(), rows)
                self.assertEqual(call("proposals", "Keys")["pending"], [])
                if os.getenv("PX_TEAM_CAPTURES"):
                    destination = Path(os.environ["PX_TEAM_CAPTURES"])
                    destination.mkdir(exist_ok=False)
                    for name in ("saved.png", "proposed.png", "difference.png", "drag.png",
                                 "draft-blocked.png", "approve-focus.png"):
                        shutil.copyfile(app / name, destination / name)


if __name__ == "__main__":
    unittest.main()
