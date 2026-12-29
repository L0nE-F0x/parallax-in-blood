"""Offline tests for tools/blood_watch.py. No request leaves the machine."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import blood_watch as watch  # noqa: E402

NOTES = """# Blood 1.2.4

## Breaking
- Renames a thing nobody here uses.

## Fixes
- **FFI:** `extern service` calls pass small structs correctly.
  The wrapped half of the same note.
- Better colours on the website.\x1b[2J

## Assets
- `blood-1.2.4-linux-x86_64.tar.gz`
"""


def release(tag, body="", **more):
    return dict(tag_name=tag, body=body, published_at="2030-01-02T00:00:00Z", draft=False, prerelease=False,
                assets=[dict(name=f"blood-{tag[1:]}-linux-x86_64.tar.gz", digest="sha256:" + "a" * 64),
                        dict(name="../escape", digest=None)], **more)


class BloodWatch(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "workspace.blood").write_text('Workspace {\n    toolchain: "1.2.3"\n}\n')
        (self.root / "build.py").write_text('"""Uses Blood 1.2.3."""\nPIN = "1.2.3"\nOTHER = "1.2.30 11.2.3 1.2.3.4"\n')
        (self.root / "GUIDE.md").write_text("Blood 1.2.3\n")
        (self.root / "bin").mkdir()
        (self.root / "bin/old.py").write_text('"1.2.3"\n')

    def run_tool(self, rows, *flags):
        saved = self.root / "releases.txt"
        saved.write_text(rows if isinstance(rows, str) else json.dumps(rows))
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(watch, "fetch", side_effect=AssertionError("network")):
            code = watch.main(["--root", str(self.root), "--releases", str(saved), *flags])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        return code, out.getvalue(), err.getvalue()

    def test_newer_release(self):
        code, out, _ = self.run_tool([release("v1.2.4", NOTES), release("v1.2.3")])
        self.assertEqual(code, 1)
        self.assertIn("Renames a thing", out)
        self.assertIn("correctly. The wrapped half", out)
        self.assertNotIn("website", out)
        self.assertIn("1 other note (--all shows them)", out)
        self.assertIn("a" * 64 + "  blood-1.2.4-linux-x86_64.tar.gz", out)
        self.assertNotIn("escape", out)

    def test_control_codes_never_reach_the_terminal(self):
        _, out, _ = self.run_tool([release("v1.2.4", NOTES)], "--all")
        self.assertIn("website", out)
        self.assertNotIn("\x1b", out)

    def test_current_pin(self):
        code, out, _ = self.run_tool([release("v1.2.3"), release("v1.2.2")])
        self.assertEqual((code, "Nothing to do." in out), (0, True))

    def test_numbers_are_compared_as_numbers(self):
        _, out, _ = self.run_tool([release("v1.2.9"), release("v1.2.10")], "--json")
        result = json.loads(out)
        self.assertEqual(result["latest"], "1.2.10")
        self.assertEqual([r["version"] for r in result["newer"]], ["1.2.9", "1.2.10"])

    def test_drafts_previews_and_odd_tags_do_not_count(self):
        rows = [release("v1.2.3"), release("v2.0.0", ) | {"draft": True},
                release("v2.0.1") | {"prerelease": True}, release("v3.0.0-rc.1"), release("nightly")]
        self.assertEqual(self.run_tool(rows)[0], 0)

    def test_places_name_exact_pins_in_code(self):
        _, out, _ = self.run_tool([release("v1.2.4")], "--json")
        self.assertEqual(json.loads(out)["places"], ["build.py:1", "build.py:2", "workspace.blood:2"])

    def test_bad_answers_are_errors(self):
        for rows in ("<html>", "{}", "[]", [release("v2.0.0") | {"draft": True}]):
            code, out, err = self.run_tool(rows)
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("blood_watch: "), err)

    def test_request_is_anonymous_and_stays_on_one_host(self):
        seen = []

        class Opener:
            def open(self, request, timeout):
                seen.append(request)
                return contextlib.closing(io.BytesIO(b"[]"))
        with mock.patch.object(watch.urllib.request, "build_opener", return_value=Opener()):
            self.assertEqual(watch.fetch(), b"[]")
        self.assertEqual(seen[0].full_url, watch.RELEASES)
        self.assertEqual({k.lower(): v for k, v in seen[0].header_items()},
                         {"user-agent": "blood-watch", "accept": "application/vnd.github+json"})
        with self.assertRaises(watch.WatchError):
            watch.SameHost().redirect_request(seen[0], None, 302, "", {}, "https://example.com/x")


if __name__ == "__main__":
    unittest.main()
