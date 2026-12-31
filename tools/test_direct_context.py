"""Read-only Studio F2 context in disposable project libraries."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from . import connect, project_mcp as project
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import connect
    import project_mcp as project


@unittest.skipUnless(os.name == "posix", "Project libraries require POSIX directory locks")
class ContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.library = self.tmp / 'My "games"'
        self.library.mkdir()
        self.record = {"made_by": "px start", "library_id": "1f" * 16,
                       "destination_id": project.destination_id(self.library),
                       "engine": str(connect.ROOT), "clients": {}}
        self.marker = self.library / ".parallax/games.json"

    def run_context(self, *args):
        run = subprocess.run([sys.executable, "-I", "-B", connect.ROOT / "tools/direct_context.py", *args],
                             env=dict(os.environ, PARALLAX_PROJECTS=str(self.library), PARALLAX_REVIEW_LEAD="1",
                                      PARALLAX_PROPOSALS_ONLY="1", PARALLAX_CLIENT="codex"),
                             cwd=self.tmp, capture_output=True, check=True, timeout=15)
        self.assertEqual(run.stderr, b"")
        self.assertRegex(run.stdout, rb"\A(?:[0-9a-f]{64}|-) [aw-]{8}\n\Z")
        return run.stdout.decode("ascii").split()

    def configure(self, key, role):
        entry = connect.server_entry(self.library, role)
        entry["env"].update(PARALLAX_CLIENT=key, PARALLAX_LIBRARY_ID=self.record["library_id"],
                            PARALLAX_DESTINATION_ID=self.record["destination_id"])
        spec = connect.CLIENTS[key]
        path = connect.target(spec, self.library, None)
        path.parent.mkdir(exist_ok=True)
        path.write_text(connect.edited(spec, "", entry)[0])
        self.record["clients"][key] = role
        self.marker.parent.mkdir(exist_ok=True)
        self.marker.write_text(json.dumps(self.record))
        return path

    def test_project_matches_mcp_after_an_edit(self):
        self.configure("codex", "worker")
        with connect.Client(connect.server_entry(self.library, "author")) as mcp:
            mcp.hello()
            name = "Harbor_1"
            made = mcp.tool("project_create", project=name, template="harbor", include_image=False)
            before = mcp.tool("project_inspect", project=name)["revision"]
            self.assertEqual(before, made["revision"])
            self.assertEqual(self.run_context(self.library, name), [before, "-w------"])
            mcp.tool("project_patch", project=name, revision=before, include_image=False,
                     operations=[dict(op="add", x=-218, z=1202, height=30, yaw=0)])
            after = mcp.tool("project_inspect", project=name)["revision"]
            self.assertNotEqual(after, before)
            self.assertEqual(self.run_context(self.library, name), [after, "-w------"])
            self.assertEqual(self.run_context(self.library, "../" + self.library.name + "/" + name), ["-", "-w------"])
            (self.library / "Alias").symlink_to(self.library / name)
            self.assertEqual(self.run_context(self.library, "Alias"), ["-", "-w------"])

    def test_invalid_project_does_not_disclose_content_or_hide_another_role(self):
        self.configure("codex", "worker")
        game = self.library / "Fresh"
        game.mkdir()
        (game / "parallax.json").write_bytes(b"private malformed project")
        self.assertEqual(self.run_context(self.library, "Fresh"), ["-", "-w------"])

    def test_local_roles_need_matching_marker_and_settings(self):
        clients = ("claude-code", "codex", "gemini", "antigravity", "opencode", "cursor", "vscode", "windsurf")
        paths = [self.configure(key, "worker" if i % 2 else "author") for i, key in enumerate(clients)]
        self.assertEqual(self.run_context(self.library), ["-", "awawawaw"])
        paths[0].write_text("{broken")
        paths[1].write_text(paths[1].read_text().replace('PARALLAX_PROPOSALS_ONLY = "1"', 'PARALLAX_PROPOSALS_ONLY = "0"'))
        self.record["clients"]["opencode"] = "worker"
        self.record["clients"]["cursor"] = "lead"
        self.marker.write_text(json.dumps(self.record))
        before = {path: path.read_bytes() for path in self.library.rglob("*") if path.is_file()}
        self.assertEqual(self.run_context(self.library, "Missing"), ["-", "--aw--aw"])
        self.assertEqual(before, {path: path.read_bytes() for path in self.library.rglob("*") if path.is_file()})
        copied = self.tmp / "copied"
        shutil.copytree(self.library, copied)
        self.assertEqual(self.run_context(copied), ["-", "--------"])
        self.marker.write_text("{")
        self.assertEqual(self.run_context(self.library), ["-", "--------"])

    def test_invalid_target_never_falls_back_to_environment(self):
        self.configure("codex", "author")
        linked = self.tmp / "link"
        linked.symlink_to(self.library)
        for args in ((), (linked,), (self.library.name,), (self.tmp / "absent",), (self.library, "A", "B")):
            self.assertEqual(self.run_context(*args), ["-", "--------"])
        self.assertFalse((self.tmp / "absent").exists())


if __name__ == "__main__":
    unittest.main()
