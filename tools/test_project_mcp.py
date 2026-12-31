"""Project stdio protocol and storage tests. Set PARALLAX_MCP_GL_TEST=1 for the native workflow."""
import base64
import contextlib
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import zlib

if __package__:
    from . import connect, parallax_mcp as bridge, project_mcp as project, team
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import connect
    import parallax_mcp as bridge
    import project_mcp as project
    import team


SDK = bridge.ROOT
ADD = dict(op="add", x=-218, z=1202, height=30, yaw=0)
GL = os.getenv("PARALLAX_MCP_GL_TEST") == "1"


def request(method, **params):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}


def tool(name, /, **args):
    return request("tools/call", name="project_" + name, arguments=args)


def filled(data, inspect):
    """A change returns only what changed. Add the scene that it left, for tests that look at all of it."""
    if "counts" not in data or data.get("dry_run"):
        return data
    scene = inspect()["structuredContent"]
    if scene["revision"] != data["revision"]:
        raise AssertionError("The returned revision is not the saved one")
    return {**scene, **data}


def whole(server, data, project):
    return filled(data, lambda: server.handle(tool("inspect", project=project))["result"])


class Stdio:
    def __init__(self, case, directory):
        self.p = subprocess.Popen([sys.executable, "-I", "-B", SDK / "tools/parallax_mcp.py"],
                                  env=dict(os.environ, PARALLAX_PROJECTS=str(directory)),
                                  cwd=directory, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        case.addCleanup(self.close)
        self.send(request("initialize", protocolVersion="2025-06-18"))

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=10)
        self.p.stdout.close()

    def send(self, msg):
        print(json.dumps(msg), file=self.p.stdin, flush=True)
        return json.loads(self.p.stdout.readline())

    def call(self, name, /, **args):
        return self.send(tool(name, **args))["result"]


def sample_png(pixels=(), padding=0, kind=0):
    review = project.review
    header = struct.pack(">IIBBBBB", 800, 450, 8, 6, 0, 0, 0)
    rows = bytearray((bytes([kind]) + b"\0\0\0\xff" * 800) * 450)
    for x, y, value in pixels:
        start = 1 + y * 3201 + x * 4
        rows[start:start + 4] = bytes(value)
    return (review.PNG + review._chunk(b"IHDR", header)
            + review._chunk(b"IDAT", zlib.compress(rows + bytes(padding))) + review._chunk(b"IEND", b""))


@unittest.skipUnless(os.name == "posix", "Requires POSIX directory locking")
class Access(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.library = self.tmp / "My games"
        self.library.mkdir()
        self.marker = self.library / ".parallax" / "games.json"
        self.token = "abc0" * 8
        self.record = {"made_by": "px start", "library_id": self.token, "destination_id": project.destination_id(self.library),
                       "engine": str(SDK), "clients": {"codex": "author"}}
        self.enterContext(patch.dict(os.environ, PARALLAX_PROJECTS=str(self.library)))
        for key in (*connect.MANAGED, *connect.ROLE_FLAGS, "PARALLAX_WEB_PREVIEW"):
            os.environ.pop(key, None)

    def server(self, one_shot=False, **env):
        with patch.dict(os.environ, env):
            server = bridge.Server(one_shot=one_shot)
        server.handle(request("initialize"))
        return server

    def test_list_opt_in_role_session_and_legacy(self):
        server = self.server()
        listing = server.handle(request("tools/list"))
        self.assertLess(len(json.dumps(listing, separators=(",", ":"))), 70000)
        spec = next(t["inputSchema"] for t in listing["result"]["tools"] if t["name"] == "project_list")
        self.assertEqual(spec["properties"]["include_access"], {"type": "boolean"})
        original = server.handle(tool("list"))
        self.assertEqual(original["result"]["content"][0]["text"], '{"projects":[],"more":false}')
        self.assertEqual(server.handle(tool("list", include_access=False)), original)
        self.assertTrue(server.handle(tool("list", include_access=1))["result"]["isError"])
        for worker, lead, role in (("0", "0", "author"), ("0", "1", "lead"), ("1", "1", "worker")):
            # The effective role is fixed at launch, even when both flags were set.
            session = self.server(True, PARALLAX_PROPOSALS_ONLY=worker, PARALLAX_REVIEW_LEAD=lead)
            page = session.handle(tool("list", include_access=True))["result"]["structuredContent"]
            self.assertEqual(page["access"], dict(role=role, session="one-shot", library_id=None,
                                                  destination_id=project.destination_id(self.library)))
        self.assertEqual(list(self.library.iterdir()), [])

    def test_identity_across_pages_and_identical_copies(self):
        self.marker.parent.mkdir()
        self.marker.write_text(json.dumps(self.record))
        server = self.server()
        names = [f"P{i:02}" for i in range(65)]
        for name in names:
            (self.library / name).mkdir()
        with patch.object(project, "Project"):
            first = server.handle(tool("list", include_access=True))["result"]["structuredContent"]
            last = server.handle(tool("list", after=names[63], include_access=True))["result"]["structuredContent"]
        access = first["access"]
        self.assertEqual(first, dict(projects=names[:64], more=True, access=access))
        self.assertEqual(last, dict(projects=names[64:], more=False, access=access))
        self.assertEqual(access["library_id"], self.token)
        self.assertRegex(access["destination_id"], "^[0-9a-f]{32}$")
        copy = self.tmp / "Other" / ".parallax" / "games.json"
        copy.parent.mkdir(parents=True)
        copy.write_bytes(self.marker.read_bytes())
        client = Stdio(self, copy.parent.parent)
        result = client.call("list", include_access=True)
        self.assertNotIn(str(self.tmp), json.dumps(result))
        other = result["structuredContent"]["access"]
        self.assertEqual(other, dict(access, destination_id=project.destination_id(copy.parent.parent)))
        self.assertEqual(other["session"], "persistent")
        self.assertNotEqual(other["destination_id"], access["destination_id"])

    def test_invalid_or_linked_markers_do_not_identify_a_library(self):
        self.marker.parent.mkdir()
        valid = json.dumps(self.record)
        for text in ("{", "[]", valid.replace(self.token, self.token.upper()), valid + " " * 65536, valid.replace(self.token, "bad"),
                     valid.replace("px start", "other"), '{"library_id":"wrong",' + valid[1:]):
            self.marker.write_text(text)
            self.assertIsNone(project.library_id(self.library))
        self.marker.unlink()
        os.mkfifo(self.marker)
        self.assertIsNone(project.library_id(self.library))
        self.marker.unlink()
        outside = self.tmp / "games.json"
        outside.write_text(valid)
        self.marker.symlink_to(outside)
        self.assertIsNone(project.library_id(self.library))
        self.marker.unlink()
        self.marker.parent.rmdir()
        self.marker.parent.symlink_to(self.tmp)
        self.assertIsNone(project.library_id(self.library))

    def test_managed_session_rechecks_config_and_marker_before_writes(self):
        self.marker.parent.mkdir()
        self.marker.write_text(json.dumps(self.record))
        entry = connect.server_entry(self.library)
        entry["env"].update(PARALLAX_CLIENT="codex", PARALLAX_LIBRARY_ID=self.token,
                            PARALLAX_DESTINATION_ID=project.destination_id(self.library))
        client = connect.CLIENTS["codex"]
        path = connect.target(client, self.library, None)
        path.parent.mkdir()
        initial = connect.edited(client, "", entry)[0]
        path.write_text(initial)
        server = self.server(**entry["env"])
        page = server.handle(tool("list", include_access=True))["result"]["structuredContent"]
        self.assertEqual(page["access"]["role"], "author")
        base = server.handle(tool("create", project="First", template="harbor", include_image=False))["result"]["structuredContent"]
        scene = self.library / "First" / "scene.pxs"
        before = scene.read_bytes()

        def refuses(stale):
            result = stale.handle(tool("patch", project="First", revision=base["revision"], operations=[ADD],
                                       include_image=False))["result"]
            self.assertTrue(result["isError"])
            self.assertIn("run setup and restart", result["content"][0]["text"])
            self.assertEqual(scene.read_bytes(), before)

        for key in connect.MANAGED:
            refuses(self.server(**{k: v for k, v in entry["env"].items() if k != key}))
        refuses(self.server(True, **dict(entry["env"], PARALLAX_DESTINATION_ID="0" * 32)))
        path.write_text(initial.replace("parallax_mcp.py", "elsewhere.py"))
        refuses(server)
        path.write_text("{ malformed")
        refuses(server)
        path.write_text(initial)
        for change in ({"destination_id": "0" * 32}, {"library_id": "b" * 32}, {"engine": str(self.tmp)}):
            self.marker.write_text(json.dumps({**self.record, **change}))
            refuses(server)
        self.marker.write_text(json.dumps(self.record))
        entry["env"]["PARALLAX_PROPOSALS_ONLY"] = "1"
        path.write_text(connect.edited(client, initial, entry)[0])
        refuses(server)
        self.marker.write_text(json.dumps(dict(self.record, clients={"codex": "worker"})))
        refuses(server)
        worker = self.server(**entry["env"])
        self.assertNotIn("project_patch", worker.tools)
        self.assertEqual(worker.handle(tool("list"))["result"]["structuredContent"]["projects"], ["First"])
        path.write_text(initial)
        refuses(server)
        self.marker.unlink()
        refuses(server)

    def test_a_restart_of_the_computer_changes_neither_folder_nor_revision(self):
        """Btrfs, a memory disk and some drives get another device number with each start."""
        def restarted(info):
            fields = {k: getattr(info, k) for k in dir(info) if k.startswith("st_")}
            return types.SimpleNamespace(**fields | {"st_dev": info.st_dev + 7})

        lstat, status, opened = Path.lstat, Path.stat, os.fstat
        after = [patch.object(Path, "lstat", lambda path: restarted(lstat(path))),
                 patch.object(Path, "stat", lambda path, **kw: restarted(status(path, **kw))),
                 patch.object(os, "fstat", lambda file: restarted(opened(file)))]
        self.marker.parent.mkdir()
        self.marker.write_text(json.dumps(self.record))
        made = self.server().handle(tool("create", project="First", template="harbor", include_image=False))
        revision = made["result"]["structuredContent"]["revision"]
        # An ID that an earlier kit wrote holds the device number of its day.
        info = self.library.stat()
        legacy = hashlib.sha256(os.fsencode(self.library) + f"\0{info.st_dev}:{info.st_ino}".encode()).hexdigest()[:32]
        self.assertNotEqual(legacy, project.destination_id(self.library))
        for saved, proof in [(self.record["destination_id"], {}), (legacy, {}), (legacy, {"verified_destination": self.record["destination_id"]})]:
            entry = connect.server_entry(self.library)
            entry["env"].update(PARALLAX_CLIENT="codex", PARALLAX_LIBRARY_ID=self.token, PARALLAX_DESTINATION_ID=saved)
            path = connect.target(connect.CLIENTS["codex"], self.library, None)
            path.parent.mkdir(exist_ok=True)
            path.write_text(connect.edited(connect.CLIENTS["codex"], "", entry)[0])
            self.marker.write_text(json.dumps(dict(self.record, destination_id=saved, **proof)))
            for restart in ([], after):
                with contextlib.ExitStack() as stack:
                    for change in restart:
                        stack.enter_context(change)
                    server = self.server(**entry["env"])
                    page = server.handle(tool("list", include_access=True))["result"]
                    self.assertEqual(project.Project(self.library / "First").revision, revision)
                    if restart and saved == legacy and not proof:
                        # A device change alone cannot distinguish a reboot from
                        # a replacement drive for an unverified legacy marker.
                        self.assertTrue(page.get("isError"))
                        self.assertIn("Cannot verify", page["content"][0]["text"])
                    else:
                        self.assertFalse(page.get("isError"), page["content"][0]["text"])
                        self.assertEqual(page["structuredContent"]["access"]["destination_id"], saved)
            if proof:
                # Even if an old device number comes back, the recorded
                # filesystem identity is now authoritative.
                changed = types.SimpleNamespace(f_fsid=os.statvfs(self.library).f_fsid + 1)
                with patch.object(os, "statvfs", return_value=changed):
                    page = server.handle(tool("list", include_access=True))["result"]
                    self.assertTrue(page.get("isError"))
        # The place and the folder itself still count, for both kinds of ID.
        other = self.tmp / "Other"
        shutil.copytree(self.library, other)
        for saved in (self.record["destination_id"], legacy):
            self.assertNotEqual(project.destination_id(other, saved), saved)
        self.library.rename(self.tmp / "Aside")
        other.rename(self.library)
        for saved in (self.record["destination_id"], legacy):
            self.assertNotEqual(project.destination_id(self.library, saved), saved)

    def test_managed_one_shot_reads_each_folder_config_format(self):
        self.marker.parent.mkdir()
        for key in ("codex", "claude-code", "opencode"):
            spec = connect.CLIENTS[key]
            entry = connect.server_entry(self.library, "worker")
            entry["env"].update(PARALLAX_CLIENT=key, PARALLAX_LIBRARY_ID=self.token,
                                PARALLAX_DESTINATION_ID=self.record["destination_id"])
            path = connect.target(spec, self.library, None)
            path.parent.mkdir(exist_ok=True)
            path.write_text(connect.edited(spec, "", entry)[0])
            self.marker.write_text(json.dumps(dict(self.record, clients={key: "worker"})))
            server = self.server(True, **entry["env"])
            page = server.handle(tool("list", include_access=True))["result"]["structuredContent"]
            self.assertEqual(page["access"], dict(role="worker", session="one-shot", library_id=self.token,
                                                  destination_id=self.record["destination_id"]))


class PixelTests(unittest.TestCase):
    def test_rgb_tolerance_budget_and_bounds_ignore_alpha(self):
        original = sample_png()
        changed = sample_png([(7, 9, (9, 30, 4, 0)), (79, 3, (0, 9, 0, 0)),
                            (210, 90, (0, 8, 0, 255)), (0, 0, (0, 0, 0, 10))])
        result, strip = project.review.compare(original, changed, 8, 1, True)
        self.assertEqual(result["changed_pixels"], 2)
        self.assertFalse(result["passed"])
        self.assertEqual(result["peak_channel_error"], 30)
        self.assertEqual(result["bounds"], {"x": 7, "y": 3, "width": 73, "height": 7})
        self.assertAlmostEqual(result["mean_channel_error"], 60 / (800 * 450 * 3))
        self.assertEqual(struct.unpack(">II", strip[16:24]), (2400, 450))
        result, image = project.review.compare(original, changed, 8, 2, False)
        self.assertTrue(result["passed"])
        self.assertIsNone(image)

    def test_png_safety_and_predictors(self):
        raw = sample_png()
        for bad in [b"", raw[:33], raw[:-1], raw + b"extra", raw[:50] + bytes([raw[50] ^ 1]) + raw[51:],
                    sample_png(padding=1 << 20), sample_png(kind=5)]:
            with self.assertRaises(ValueError):
                project.review.rgb(bad)
        for kind, result in enumerate(([6, 10, 19], [6, 16, 35], [16, 30, 49],
                                      [11, 25, 46], [16, 30, 49])):
            row = bytearray([6, 10, 19])
            project.review._unfilter(row, [10, 20, 30], kind, 1)
            self.assertEqual(list(row), result)


@unittest.skipUnless(os.name == "posix", "Requires POSIX directory locking")
class Storage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.library = self.tmp / "projects"
        self.library.mkdir()
        self.enterContext(patch.dict(os.environ, PARALLAX_PROJECTS=str(self.library)))
        self.render = self.enterContext(patch.object(project, "render", return_value=b"image"))
        self.server = bridge.Server()
        self.server.handle(request("initialize"))
        self.root = self.library / "test"
        self.scene = self.root / "scene.pxs"
        self.meta = self.root / "parallax.json"
        self.base = self.call("create", template="harbor")
        self.rev = self.base["revision"]
        self.render.reset_mock()

    def call(self, name, /, *, error=False, **args):
        if name != "list":
            args.setdefault("project", "test")
        result = self.server.handle(tool(name, **args))["result"]
        self.assertEqual(result.get("isError", False), error, result["content"][0])
        if error:
            return result
        self.assertEqual(result["structuredContent"], json.loads(result["content"][0]["text"]))
        return whole(self.server, result["structuredContent"], args.get("project"))

    def freeze(self, **kwargs):
        self.render.return_value = sample_png()
        return self.call("baseline", revision=self.call("inspect")["revision"], **kwargs)["baseline"]

    def proposal(self, revision=None, **args):
        defaults = dict(revision=revision or self.rev, author="Crew 7", task="Raise lookout",
                        operations=[dict(op="edit", id=2, height=28)], shot="wide", focus_id=1)
        return self.call("propose", **{**defaults, **args})

    def test_receipt_survives_a_lost_reply_and_a_new_connection(self):
        req = dict(revision=self.rev, operations=[ADD], request_id="bridge_42")
        receipts = self.root / ".mcp-requests"
        self.call("patch", **req, dry_run=True)
        self.assertFalse(receipts.exists())
        made = self.call("patch", **req)
        self.assertFalse(made["repeated"])
        self.assertEqual(made["base_revision"], self.rev)
        self.assertEqual(made["request_id"], req["request_id"])
        self.assertEqual(len(made["added_ids"]), 1)
        files = sorted((self.root / ".mcp-history").iterdir())
        self.assertEqual(len(files), 1)
        self.server = bridge.Server()
        self.server.handle(request("initialize"))
        self.render.reset_mock()
        ack = self.call("patch", **dict(reversed(list(req.items()))))
        self.assertTrue(ack["repeated"])
        self.assertEqual(ack["added_ids"], made["added_ids"])
        self.assertEqual(ack["snapshot"], made["snapshot"])
        self.assertEqual(ack["revision"], made["revision"])
        self.assertEqual(sorted((self.root / ".mcp-history").iterdir()), files)
        self.render.assert_not_called()
        other = dict(req, operations=[dict(ADD, x=15)])
        self.assertEqual(self.call("patch", **other, error=True)["structuredContent"]["error"], "request_conflict")
        peer = self.call("patch", revision=made["revision"], operations=[dict(op="edit", id=1, yaw=95)])
        changed = self.call("patch", **req, error=True)
        self.assertIn("Already applied", changed["content"][0]["text"])
        self.assertIn(made["snapshot"], changed["content"][0]["text"])
        err = changed["structuredContent"]
        self.assertEqual(err, dict(error="stale_revision", request_id="bridge_42", revision=peer["revision"],
                                   applied_revision=made["revision"], snapshot=made["snapshot"]))
        self.assertEqual(self.call("inspect")["revision"], peer["revision"])
        self.assertEqual(self.call("patch", **dict(req, revision=peer["revision"]), error=True)
                         ["structuredContent"]["error"], "request_conflict")

    def test_incomplete_patch_receipt_cannot_repeat_a_save_or_follow_a_link(self):
        req = dict(revision=self.rev, operations=[ADD], request_id="bridge_09")
        for wrong in ("short", "a" * 65, "../outside", 5):
            self.call("patch", **dict(req, request_id=wrong), error=True)
        self.assertFalse((self.root / ".mcp-requests").exists())
        with patch.object(project.PatchRequest, "finish", side_effect=OSError("disk full")):
            made = self.call("patch", **req)
        self.assertIn("Saved", made["warning"])
        record, = (self.root / ".mcp-requests").iterdir()
        self.assertEqual(self.call("patch", **req, error=True)["structuredContent"]["error"], "request_unconfirmed")
        record.unlink()
        target = self.tmp / "other"
        target.write_bytes(b"other")
        record.symlink_to(target)
        self.assertEqual(self.call("patch", **req, error=True)["structuredContent"]["error"], "request_unconfirmed")
        self.assertEqual(target.read_bytes(), b"other")
        self.assertEqual(self.call("inspect")["revision"], made["revision"])
        with patch.dict(project.STORAGE_LIMITS, {".mcp-requests": 1}):
            self.call("patch", revision=made["revision"], operations=[ADD], request_id="bridge_11", error=True)
        self.assertEqual(self.call("inspect")["revision"], made["revision"])

    def test_no_change_does_not_reserve_the_request(self):
        ops = [dict(op="edit", id=1, yaw=95)]
        rev = self.call("patch", revision=self.rev, operations=ops)["revision"]
        for _ in range(2):
            refused = self.call("patch", revision=rev, request_id="harbor_20", operations=ops, error=True)
            self.assertIn("No change", refused["content"][0]["text"])
        self.assertFalse((self.root / ".mcp-requests").exists())
        self.assertFalse(self.call("patch", revision=rev, request_id="harbor_20", operations=[ADD])["repeated"])

    def test_pending_request_after_interruption_does_not_apply_on_its_own(self):
        req = dict(revision=self.rev, operations=[ADD], request_id="bridge_12")
        with patch.object(project, "save_snapshot", side_effect=OSError("write interrupted")):
            self.call("patch", **req, error=True)
        self.assertEqual(self.call("inspect")["revision"], self.rev)
        self.assertEqual(self.call("patch", **req, error=True)["structuredContent"]["error"], "request_unconfirmed")
        self.assertEqual(self.call("inspect")["revision"], self.rev)
        self.assertEqual(list((self.root / ".mcp-history").iterdir()), [])

    def test_named_hierarchy_roundtrip_filter_clear_and_restore(self):
        changes = [dict(op="edit", id=1, name="Main Tower", group="South End"),
                   dict(op="edit", id=2, group="South End/Road A"),
                   dict(ADD, name="Tower 2", group="South End/Road A/Block_3"),
                   dict(ADD, group="South Ends"), ADD]
        result = self.call("patch", revision=self.rev, operations=changes)
        original = self.scene.read_bytes()
        self.assertTrue(original.startswith(b"PARALLAX 5\n"))
        self.assertIn(b" Main~Tower South~End\n", original)
        self.assertIn(b" - South~End/Road~A\n", original)
        self.assertIn(b" Tower~2 South~End/Road~A/Block_3\n", original)
        self.assertEqual(self.call("inspect")["instances"], result["instances"])

        def ids(**args):
            return [item["id"] for item in self.call("query", **args)["matches"]]
        self.assertEqual(ids(group="South End"), [1, 2, 3])
        self.assertEqual(ids(group="south end"), [])
        self.assertEqual(ids(group="South End/Road A", name="ToW"), [3])
        self.assertEqual(ids(name="Tower"), [1, 3])
        self.assertEqual(ids(group=""), [5])
        cleared = self.call("patch", revision=result["revision"], operations=[
            dict(op="edit", id=i, name="", group="") for i in range(1, 5)])
        self.assertTrue(self.scene.read_bytes().startswith(b"PARALLAX 4\n"))
        self.assertEqual(ids(group=""), [1, 2, 3, 4, 5])
        self.call("revert", revision=cleared["revision"], snapshot=cleared["snapshot"])
        self.assertEqual(self.scene.read_bytes(), original)

    def test_rigid_transform_with_ordered_pivot_and_inverse(self):
        scene = self.call("patch", revision=self.rev, operations=[
            dict(op="edit", id=1, x=12, z=-6, yaw=335, name="Signal"),
            dict(op="edit", id=2, x=9, z=-2, yaw=20, group="Beacon")])
        before = self.scene.read_bytes()
        op = dict(op="transform", ids=[2, 1], dx=6, dz=-3, turns=1)
        after = self.call("patch", revision=scene["revision"], operations=[op])
        self.assertEqual(after["instances"], [
            dict(scene["instances"][0], x=11, z=-8, yaw=65),
            dict(scene["instances"][1], x=15, z=-5, yaw=110)])
        self.call("patch", revision=after["revision"], operations=[
            dict(op="transform", ids=[2, 1], dx=-6, dz=3, turns=-1)])
        self.assertEqual(self.scene.read_bytes(), before)

    def test_copies_are_one_step_and_a_moved_original_is_a_conflict(self):
        one, two = self.base["instances"]
        op = dict(op="copy", ids=[2, 1], dx=6, dz=-3)
        # A peer moves one of them after this agent looked: the copy would not be what its author saw.
        pack = self.freeze()
        moved = self.call("patch", revision=self.rev, operations=[dict(op="edit", id=1, x=one["x"] + 1)])
        late = self.call("merge", revision=moved["revision"], baseline=pack, operations=[op], error=True)
        self.assertIn("edited_by_peer", json.dumps(late))
        self.call("revert", revision=moved["revision"], snapshot=moved["snapshot"])
        now = self.call("inspect")
        done = self.call("patch", revision=now["revision"], operations=[op])
        self.assertEqual(done["added_ids"], [now["next_id"], now["next_id"] + 1])
        self.assertEqual(done["instances"][2:], [dict(p, id=i, x=p["x"] + 6, z=p["z"] - 3) for p, i in zip((two, one), done["added_ids"])])
        for bad in (dict(ids=[1]), dict(ids=[1], dx=0), dict(ids=[1, 9], dx=1), dict(ids=[1, 1], dx=1), dict(ids=[], dx=1), dict(ids=[1], dx=1, turns=1)):
            self.call("patch", revision=done["revision"], operations=[dict(op="copy", **bad)], error=True)
        self.assertEqual(self.call("inspect")["revision"], done["revision"])

    def test_labels_transform_validation_and_scene_bounds(self):
        for field, value in [("name", "A" * 25), ("name", "-"), ("name", "A/B"), ("name", " A"),
                             ("name", "1~2"), ("name", "A\n"), ("name", "Aé"), ("group", "A//B"),
                             ("group", "A/ B"), ("group", "A /B"), ("group", "A/B/C/D"),
                             ("group", "A" * 40), ("group", "/A"), ("group", "B/"), ("group", True)]:
            self.call("patch", revision=self.rev, operations=[dict(ADD, **{field: value})], error=True)
        for ids in [[], [2, 2], [0], [True], [None], 1, ["1"], [[1]], [1, 3], list(range(1, 130))]:
            self.call("patch", revision=self.rev, operations=[dict(op="transform", ids=ids, dx=1)], error=True)
        for op in [{}, dict(turns=0), dict(turns=4), dict(turns=True), dict(dx=0.5), dict(dz=-3701)]:
            self.call("patch", revision=self.rev, operations=[dict(op="transform", ids=[1], **op)], error=True)
        self.call("patch", revision=self.rev, error=True, operations=[
            dict(op="edit", id=2, x=1850), dict(op="transform", ids=[1, 2], dx=1)])
        self.proposal(error=True, operations=[dict(op="transform", ids=list(range(1, 129)), dx=1)] * 128)
        self.assertEqual(self.call("inspect"), self.base)
        self.assertEqual(self.call("history")["snapshots"], [])
        self.render.assert_not_called()
        header = b"PARALLAX 5\n0 3 8 3" + b" -1 -1" * 8 + b"\n0 0 1 0 0 1"
        for tail in [b"", b" -", b" - - -", b" . -", b" Name -/-", b" Bad~ /", b" - A//B", b" - A~"]:
            self.scene.write_bytes(header + tail + b"\n")
            self.call("inspect", error=True)

    def test_named_capacity_and_rotation_bounds(self):
        self.scene.write_bytes(b"PARALLAX 4\n0 3 8 2147483519" + b" -1 -1" * 8 + b"\n")
        add = dict(ADD, x=-1850, z=-1850, height=100, yaw=359, name="A"*24, group="X"*39)
        full = self.call("patch", revision=self.call("inspect")["revision"], operations=[add] * 128)
        self.assertLess(len(self.scene.read_bytes()), project.SCENE_LIMIT)
        self.assertEqual(full["added_ids"][-1], 2147483646)
        moved = self.call("patch", revision=full["revision"], operations=[
            dict(op="transform", ids=full["added_ids"], turns=-3, dx=3700, dz=3700)])
        self.assertTrue(all((row["x"], row["z"], row["yaw"]) == (1850, 1850, 89)
                            for row in moved["instances"]))

    def test_group_proposal_rebase_stable_id_and_metadata_conflicts(self):
        token = self.freeze()
        ops = [dict(op="edit", id=1, group="Port/Signals"), dict(op="transform", ids=[1, 2], dx=1)]
        proposal = self.proposal(operations=ops)
        peer = self.call("patch", revision=self.rev, operations=[
            dict(op="edit", id=1, name="Tower 1", z=1300), dict(ADD, group="Port/Signals")])
        rev = peer["revision"]
        result = self.call("review", token=proposal["token"], revision=rev)
        self.assertEqual(result["state"], "rebased")
        self.assertEqual(result["changes"]["edited"][0]["fields"]["group"], ["", "Port/Signals"])
        self.assertIn('group "Port/Signals"', team.show(SDK, self.root, 0, False, panel=True)[0][7])
        rejected = self.call("merge", revision=rev, baseline=token, error=True, operations=[
            dict(op="edit", id=1, name="Other"), dict(op="transform", ids=[1, 2, 3], turns=1)])
        fields = rejected["structuredContent"]["conflicts"]
        self.assertEqual([r.get("field") for r in fields], ["name", "z", None])
        self.assertEqual(fields[0]["base"], "")
        self.assertEqual(fields[-1]["reason"], "absent_from_base")
        team.decide(SDK, self.root, proposal["token"], rev, True)
        current = self.call("inspect")
        self.assertEqual(current["instances"][2], peer["instances"][2])
        self.assertEqual(current["instances"][0]["name"], "Tower 1")
        # Replaying the same relative transform would translate twice.
        conflicts = self.call("merge", revision=current["revision"], baseline=token, operations=ops,
                              error=True)["structuredContent"]["conflicts"]
        self.assertEqual([r["reason"] for r in conflicts], ["transform_input_changed"] * 2)
        clear = self.proposal(current["revision"], operations=[dict(op="edit", id=1, group="")])
        self.assertEqual(clear["changes"]["edited"][0]["fields"]["group"], ["Port/Signals", ""])
        self.call("patch", revision=current["revision"], operations=[dict(op="edit", id=1, group="Yard")])
        issue = self.call("review", token=clear["token"], error=True)["structuredContent"]["conflicts"][0]
        self.assertEqual((issue["field"], issue["requested"]), ("group", ""))

    def test_team_review_is_private_and_can_rebase_and_undo(self):
        self.assertEqual(team.show(SDK, self.root, 0, True)[0][-1], "empty")
        original = self.scene.read_bytes()
        self.render.return_value = sample_png()
        queued = self.proposal(weather=45, safe_fx=True)
        token = queued["token"]
        self.assertEqual(len(token), 64)
        self.assertEqual(self.scene.read_bytes(), original)
        self.assertEqual(self.call("inspect"), self.base)
        self.assertEqual(self.call("proposals")["pending"][0]["token"], token)
        header, preview = team.show(SDK, self.root, 15, True)
        self.assertEqual(header, ["OK", 0, 1, token, self.rev, "Crew 7", "Raise lookout",
                                  "edit #2 height 28", "ready"])
        self.assertEqual(preview, self.render.return_value)
        diff_header, strip = team.command([str(self.root), "show", "0", "--difference"])
        self.assertEqual(diff_header, header)
        self.assertEqual(struct.unpack(">II", strip[16:24]), (2400, 450))
        self.assertFalse((self.root / ".mcp-history").exists())
        self.assertEqual(self.render.call_args.args[2]["weather"], 45)
        self.assertTrue(self.render.call_args.args[2]["safe_fx"])
        # A person judges the look of a game, so the picture has its light. The patch says nothing about it.
        self.assertIn("--game-light", project.view_command(SDK, project.Project(self.root), {"shot": "hero", "lit": True}))
        self.assertNotIn("--game-light", project.view_command(SDK, project.Project(self.root), {"shot": "hero"}))
        peer = self.call("patch", revision=self.rev, operations=[dict(op="edit", id=2, yaw=205)])
        reviewed = self.call("review", token=token, revision=peer["revision"], difference=True)
        self.assertEqual(reviewed["state"], "rebased")
        self.assertIn("difference", reviewed)
        self.assertEqual(reviewed["changes"]["edited"][0]["fields"], {"height": [12, 28]})
        self.assertEqual(self.call("inspect"), {k: v for k, v in peer.items() if k in self.base})
        self.assertEqual(team.show(SDK, self.root, 0, False)[0][-1], "rebased")
        with self.assertRaises(project.Conflict):
            team.decide(SDK, self.root, token, self.rev, True)
        team.decide(SDK, self.root, token, peer["revision"], True)
        final = self.call("inspect")
        self.assertEqual(final["instances"][1], {**peer["instances"][1], "height": 28})
        queue = self.call("proposals")
        self.assertFalse(queue["pending"])
        self.assertEqual(queue["recent"][0]["decision"], "approved")
        event = queue["recent"][0]
        undo = self.call("revert", revision=final["revision"], snapshot=event["snapshot"])
        self.assertEqual(undo["instances"], peer["instances"])

    def test_proposal_rebases_only_the_axes_the_worker_requested(self):
        self.render.return_value = sample_png()
        start = self.base["instances"][0]
        x, z = start["x"] + 1, start["z"] + 2
        axis = dict(op="edit", id=start["id"], x=x)
        one = self.proposal(operations=[axis])["token"]
        both = self.proposal(operations=[dict(axis, z=start["z"])])["token"]
        peer = self.call("patch", revision=self.rev, operations=[dict(op="edit", id=start["id"], z=z)])
        disk = self.scene.read_bytes()
        rev = peer["revision"]
        review = self.call("review", token=one, revision=rev)
        self.assertEqual(review["state"], "rebased")
        self.assertEqual(review["changes"]["edited"][0]["fields"], {"x": [start["x"], x]})
        refused = self.call("review", token=both, revision=rev, error=True)
        self.assertEqual(refused["structuredContent"]["error"], "merge_conflict")
        with self.assertRaises(project.Conflict):
            team.decide(SDK, self.root, both, rev, True)
        self.assertEqual(self.scene.read_bytes(), disk)
        team.decide(SDK, self.root, one, rev, True)
        self.assertEqual(self.call("inspect")["instances"][0], {**start, "x": x, "z": z})

    def test_proposal_conflict_rejection_and_stale_review(self):
        token = self.proposal()["token"]
        peer = self.call("patch", revision=self.rev, operations=[dict(op="edit", id=2, height=75)])
        before = self.scene.read_bytes()
        conflict = self.call("review", token=token, error=True)
        self.assertEqual(conflict["structuredContent"]["error"], "merge_conflict")
        self.assertEqual(team.show(SDK, self.root, 0, True)[0][-1], "conflict")
        self.assertIsNone(team.show(SDK, self.root, 0, True)[1])
        with self.assertRaises(project.Conflict):
            team.decide(SDK, self.root, token, peer["revision"], True)
        with self.assertRaises(project.Conflict):
            team.decide(SDK, self.root, token, self.rev, False)
        team.decide(SDK, self.root, token, peer["revision"], False)
        with self.assertRaises(ValueError):
            team.decide(SDK, self.root, token, peer["revision"], False)
        self.assertEqual(self.scene.read_bytes(), before)
        self.assertEqual(self.call("proposals")["recent"][0]["decision"], "rejected")

    def test_proposal_races_with_external_edit_and_reject(self):
        token = self.proposal()["token"]
        before = self.scene.read_bytes()
        self.render.side_effect = lambda *a: (self.scene.write_bytes(before), b"image")[1]
        with self.assertRaises(project.Conflict):
            team.decide(SDK, self.root, token, self.rev, True)
        self.assertEqual(len(self.call("proposals")["pending"]), 1)
        rev = self.call("inspect")["revision"]
        self.render.side_effect = lambda *a: (team.decide(SDK, self.root, token, rev, False), b"image")[1]
        # Replacement is now an unversioned legacy scene. Reject the merge.
        with self.assertRaises(project.Conflict):
            team.decide(SDK, self.root, token, rev, True)
        team.decide(SDK, self.root, token, rev, False)
        self.render.side_effect = None
        token = self.proposal(rev)["token"]
        self.render.side_effect = lambda *a: (team.decide(SDK, self.root, token, rev, False), b"image")[1]
        with self.assertRaisesRegex(ValueError, "already decided"):
            team.decide(SDK, self.root, token, rev, True)
        self.assertEqual(self.scene.read_bytes(), before)
        self.assertFalse((self.root / ".mcp-history").exists())

    def test_interrupted_proposal_pre_and_post_swap(self):
        token = self.proposal(operations=[ADD])["token"]
        with patch.object(project, "commit", side_effect=OSError("disk unavailable")):
            with self.assertRaises(OSError):
                team.decide(SDK, self.root, token, self.rev, True)
        self.assertEqual(self.call("proposals")["pending"][0]["token"], token)
        save = team.save

        def fail_after_swap(root, board):
            if not board["applying"]:
                raise OSError("lost final journal write")
            save(root, board)

        with patch.object(team, "save", side_effect=fail_after_swap):
            self.assertIn("journal", team.decide(SDK, self.root, token, self.rev, True))
        result = self.call("proposals")
        self.assertEqual(len(self.call("inspect")["instances"]), 3)
        self.assertFalse(result["pending"])
        self.assertEqual(result["recent"][0]["decision"], "approved")
        self.assertIn(result["recent"][0]["snapshot"], self.call("history")["snapshots"])
        with self.assertRaises(ValueError):
            team.decide(SDK, self.root, token, result["revision"], True)
        self.assertEqual(len(self.call("inspect")["instances"]), 3)
        self.call("patch", revision=result["revision"], operations=[dict(op="light", sun=7)])
        self.assertEqual(self.call("proposals")["recent"][0]["decision"], "uncertain")

    def test_panel_lists_every_action_for_approval(self):
        operations = [dict(op="edit", id=2, x=-1850, z=1850, height=100, yaw=359, slot=1)] * 128
        self.render.return_value = sample_png()
        pending = self.proposal(operations=operations)
        header, strip = team.command([str(self.root), "show", "0", "--panel"])
        self.assertEqual(header[3], pending["token"])
        self.assertEqual(len(header), 9)
        self.assertLessEqual(len(header[7]), 32768)
        self.assertEqual(header[7].split(" / "), ["128 actions"] +
                         ["edit #2 height 100, slot 1, x -1850, yaw 359, z 1850"] * 128)
        self.assertEqual(header[8], "ready")
        self.assertEqual(struct.unpack(">II", strip[16:24]), (2400, 450))
        self.assertLessEqual(len(pending["summary"]), 160)

    def test_proposal_rejects_noop_including_file_upgrade(self):
        edits = [dict(op="edit", id=2, height=12)]
        self.proposal(operations=edits, error=True)
        self.proposal(operations=[dict(op="edit", id=2, height=28), *edits], error=True)
        self.render.assert_not_called()
        self.assertFalse(self.call("proposals")["pending"])
        self.assertEqual(self.call("inspect"), self.base)

    def test_proposal_confinement_labels_and_storage(self):
        for bad in [dict(author="agent\towner"), dict(author="A"*41), dict(task="bad\nOK"),
                    dict(task=".*"), dict(task="x"*91), dict(weather=-1), dict(safe_fx=1),
                    dict(operations=[ADD], focus_id=3), dict(operations=[ADD, dict(op="remove", id=3)])]:
            self.proposal(error=True, **bad)
        self.render.assert_not_called()
        path = self.root / team.BOARD
        secret = self.tmp / 'mine'
        secret.write_text("personal")
        path.symlink_to(secret)
        self.proposal(error=True)
        path.unlink()
        os.link(secret, path)
        self.proposal(error=True)
        self.assertEqual(secret.read_text(), "personal")
        path.unlink()
        self.proposal()
        valid = path.read_bytes()
        doc = json.loads(valid)
        list(doc["pending"].values())[0]["author"] = "Changed"
        for broken in (b"{}", valid[:-1], b"x"*(team.MAX_BYTES+1), json.dumps(doc).encode()):
            path.write_bytes(broken)
            self.call("proposals", error=True)
            self.proposal(error=True)
            self.assertEqual(path.read_bytes(), broken)
        path.write_bytes(valid)
        with patch.object(team, "CAPACITY", 1):
            self.proposal(error=True)
        with patch.object(team, "RETAIN", 2):
            for i in range(3):
                token = self.proposal(task=f"Request {i}")["token"]
                team.decide(SDK, self.root, token, self.rev, False)
            self.assertEqual([r["task"] for r in self.call("proposals")["recent"]], ["Request 2", "Request 1"])

    def test_lead_opt_in_never_grants_worker_decisions(self):
        with patch.dict(os.environ, PARALLAX_REVIEW_LEAD="1", PARALLAX_PROPOSALS_ONLY="0"):
            del os.environ["PARALLAX_PROJECTS"]
            self.assertEqual(bridge.Server().tools, {})
        for lead, limited, allowed in (("", "0", False), ("true", "0", False),
                                       ("1", "1", False), ("1", "0", True)):
            with self.subTest(lead=lead, limited=limited), patch.dict(
                    os.environ, PARALLAX_REVIEW_LEAD=lead, PARALLAX_PROPOSALS_ONLY=limited):
                server = bridge.Server()
                server.handle(request("initialize"))
                listing = server.handle(request("tools/list"))["result"]["tools"]
                tools = {t["name"]: t["annotations"] for t in listing}
                self.assertEqual("project_decide" in tools, allowed)
                if allowed:
                    self.assertTrue(tools["project_decide"]["destructiveHint"])
                    self.assertFalse(tools["project_decide"]["readOnlyHint"])
                else:
                    self.assertEqual(server.handle(tool("decide"))["error"]["code"], -32602)

    def test_lead_needs_matching_visual_review_on_same_connection(self):
        self.render.return_value = sample_png()
        token = self.proposal()["token"]
        other = self.proposal(task="Second")["token"]
        with patch.dict(os.environ, PARALLAX_REVIEW_LEAD="1", PARALLAX_PROPOSALS_ONLY="0"):
            self.server, peer = bridge.Server(), bridge.Server()
        for server in (self.server, peer):
            server.handle(request("initialize"))
        args = dict(project="test", token=token, revision=self.rev)
        for options in ({}, {"difference": True, "include_image": False}):
            self.call("review", **args, **options)
            self.call("decide", **args, decision="approve", error=True)
        self.call("review", **args, difference=True)
        self.assertTrue(peer.handle(tool("decide", **args, decision="approve"))["result"]["isError"])
        self.call("decide", **dict(args, token=other), decision="approve", error=True)
        self.call("decide", **args, decision="approve", error=True)
        self.assertEqual(self.call("inspect"), self.base)
        self.call("review", **args, difference=True)
        result = self.call("decide", **args, decision="approve")
        self.assertEqual(result["decision"], "approved")
        self.assertEqual(result["revision"], self.call("inspect")["revision"])
        self.assertTrue((self.root / ".mcp-history" / result["snapshot"]).is_file())
        self.call("decide", **args, decision="approve", error=True)

    def test_lead_rechecks_stale_decision_and_reject_keeps_scene(self):
        self.render.return_value = sample_png()
        with patch.dict(os.environ, PARALLAX_REVIEW_LEAD="1", PARALLAX_PROPOSALS_ONLY="0"):
            self.server = bridge.Server()
        self.server.handle(request("initialize"))
        token = self.proposal()["token"]
        self.call("review", token=token, difference=True)
        latest = self.call("patch", revision=self.rev, operations=[dict(op="light", sun=1)])
        self.call("decide", token=token, revision=self.rev, decision="approve", error=True)
        self.assertEqual(self.call("inspect")["revision"], latest["revision"])
        self.call("review", token=token, difference=True)
        result = self.call("decide", token=token, revision=latest["revision"], decision="reject")
        self.assertEqual(result["decision"], "rejected")
        self.assertEqual(self.call("inspect")["revision"], latest["revision"])
        self.assertFalse(self.call("proposals")["pending"])

    def test_conflicted_proposal_can_be_dismissed_but_never_approved_from_listing(self):
        with patch.dict(os.environ, PARALLAX_REVIEW_LEAD="1", PARALLAX_PROPOSALS_ONLY="0"):
            self.server = bridge.Server()
        self.server.handle(request("initialize"))
        token = self.proposal()["token"]
        changed = self.call("patch", revision=self.rev, operations=[dict(op="edit", id=2, height=35)])
        args = dict(token=token, revision=changed["revision"])
        self.call("review", difference=True, error=True, **args)
        self.call("decide", decision="reject", error=True, **args)
        self.assertEqual(self.call("proposals")["pending"][0]["token"], token)
        self.call("decide", decision="approve", error=True, **args)
        self.call("decide", decision="reject", error=True, **args)
        self.call("proposals")
        self.assertEqual(self.call("decide", decision="reject", **args)["decision"], "rejected")
        self.assertEqual(self.call("inspect")["revision"], changed["revision"])
        self.assertFalse(self.call("proposals")["pending"])

    def test_proposal_only_server_restricts_publication(self):
        with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1"):
            limited = bridge.Server()
        limited.handle(request("initialize"))
        self.assertEqual(set(limited.tools), project.READ_ONLY | {"project_propose"})
        for name in ("create", "patch", "merge", "revert", "add_asset", "export", "approve", "reject"):
            self.assertEqual(limited.handle(tool(name))["error"]["code"], -32602)
        result = limited.handle(tool("propose", project="test", revision=self.rev, author="Sky",
                                     task="Set dusk", operations=[dict(op="light", sun=6)]))
        self.assertIn("token", result["result"]["structuredContent"])
        self.assertEqual(self.call("inspect"), self.base)

    @unittest.skipUnless((SDK / "bin/parallax").is_file(), "make bin/parallax for saved scene comparisons")
    def test_saved_scene_comparison_is_paged_revision_bound_and_read_only(self):
        named = self.call("patch", revision=self.rev, operations=[dict(op="edit", id=1, name="Main Tower")])
        additions = [dict(ADD, x=-240 + i, name=f"Rock {i}") for i in range(14)]
        saved = self.call("patch", revision=named["revision"],
                          operations=[dict(op="edit", id=1, name="North Tower"), dict(op="remove", id=2), *additions])
        ref = dict(snapshot=saved["snapshot"], revision=saved["revision"])
        self.render.reset_mock()
        before = self.scene.read_bytes()
        listed = self.call("history")
        self.assertEqual(listed["snapshots"][0], ref["snapshot"])
        first = self.call("history", **ref)
        self.assertEqual((first["total"], first["next_offset"], first["truncated"]), (16, 12, False))
        last = self.call("history", offset=first["next_offset"], **ref)
        self.assertNotIn("next_offset", last)
        rows = first["rows"] + last["rows"]
        self.assertEqual((len(rows), rows[0]["id"], rows[0]["frame"]), (16, 1, True))
        self.assertIn("Main Tower  to  North Tower", rows[0]["detail"])
        self.assertEqual((rows[-1]["id"], rows[-1]["frame"]), (2, False))
        self.assertEqual(self.call("history", id=2, **ref)["rows"], [rows[-1]])
        self.assertEqual(self.call("history", id=1, **ref)["rows"], [rows[0]])
        self.assertEqual(self.call("history", id=999, **ref)["rows"], [])
        self.assertEqual(self.scene.read_bytes(), before)
        self.assertEqual(self.call("history"), listed)
        for invalid in [dict(offset=17), dict(revision=self.rev), dict(snapshot="../scene.pxs"),
                        dict(baselines=True), dict(before=saved["snapshot"])]:
            self.call("history", error=True, **{**ref, **invalid})
        self.call("history", error=True, snapshot=ref["snapshot"])
        self.call("history", error=True, offset=0)
        damaged = self.root / ".mcp-history" / "9999999999999999999-abcdefabcdef.pxs"
        damaged.write_bytes(b"PARALLAX 6")
        self.call("history", error=True, snapshot=damaged.name, revision=saved["revision"])
        damaged.write_bytes(b"X" * (project.GAME_LIMIT + 1))
        self.call("history", error=True, snapshot=damaged.name, revision=saved["revision"])
        if os.name == "posix":
            damaged.unlink()
            damaged.symlink_to(self.scene)
            self.call("history", error=True, snapshot=damaged.name, revision=saved["revision"])
        self.assertEqual(self.scene.read_bytes(), before)
        self.render.assert_not_called()

    def test_history_limits_do_not_discard_previous_work(self):
        with patch.dict(project.STORAGE_LIMITS, {".mcp-history": 1, ".mcp-baselines": 1}):
            frozen = self.freeze()
            self.call("baseline", revision=self.rev, error=True)
            self.assertEqual(self.call("history", baselines=True)["baselines"], [frozen])
            draft = self.call("patch", revision=self.rev, operations=[ADD])
            self.call("patch", revision=draft["revision"], operations=[ADD], error=True)
            token = self.proposal(draft["revision"])["token"]
            with self.assertRaisesRegex(ValueError, "Archive"):
                team.decide(SDK, self.root, token, draft["revision"], True)
            self.assertEqual(self.call("history")["remaining"], 0)
            self.assertEqual(self.call("history")["snapshots"], [draft["snapshot"]])
            self.assertEqual(self.call("inspect")["revision"], draft["revision"])

    def test_semantic_query_radius_and_tempest_roles(self):
        data = self.call("query", slot=1, model="LOOKout", near_id=1, radius=80, role="scenery")
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["matches"][0]["id"], 2)
        self.assertGreater(data["matches"][0]["distance_m"], 1)
        self.assertEqual(self.call("query", x=-218, z=1202, radius=0)["count"], 1)
        for bad in [dict(x=0, radius=4), dict(near_id=1), dict(near_id=9, radius=10),
                    dict(slot=True), dict(role="npc"), dict(limit=0)]:
            self.call("query", error=True, **bad)
        self.call("patch", revision=self.rev, operations=[ADD]*3)
        doc = json.loads(self.meta.read_bytes())
        roles = {field: i for i, field in enumerate(project.TEMPEST, 1)}
        self.meta.write_text(json.dumps({**doc, "play": "tempest", "tempest": roles}))
        rev = self.call("inspect")["revision"]
        self.assertEqual(self.call("query", role="keeper")["matches"][0]["id"], 1)
        self.assertEqual(self.call("query", role="beacon")["matches"][0]["id"], 5)
        self.call("patch", revision=rev, operations=[dict(op="remove", id=4)], error=True)
        for bad in [{}, {**roles, "coil": 1}, {**roles, "coil": True}, {**roles, "glass": 88}]:
            self.meta.write_text(json.dumps({**doc, "play": "tempest", "tempest": bad}))
            self.call("inspect", error=True)

    def test_profile_reports_native_timings_without_mutation(self):
        text = (b"Fixed view | 48 frames | 5000000 ns median | 9000000 ns p95 | 15000000 ns p99 | 15000000 ns max\n"
                b"Profile fixed | 48 frames (win 48) | CPU 5.00 med / 9.00 p95 / 15.00 p99 / 15.00 max ms | "
                b"0 hitches | GPU 4.00 med / 6.00 p95 ms | avg sim 0.00 / stream 0.00 / cull 0.12 / draw 4.80 ms\n")
        with patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, stdout=text, stderr=b"GL test")
            args = dict(revision=self.rev, frames=48, quality="balanced", operations=[ADD],
                        size="1920x1080", weather=90, safe_fx=True)
            profile = self.call("profile", budget_ms=8, **args)
            self.assertEqual(profile["frame_ms"]["p95"], 9)
            self.assertEqual(profile["gpu_ms"]["median"], 4)
            self.assertEqual(profile["mean_stage_ms"]["draw"], 4.8)
            self.assertFalse(profile["within_budget"])
            self.assertIn("--safe-fx", run.call_args.args[0])
            self.assertIn("--weather", run.call_args.args[0])
            self.assertTrue(self.call("profile", **args)["within_budget"])
            self.assertEqual(self.call("inspect"), self.base)
            self.call("profile", revision=self.rev, frames=99, error=True)
            self.call("profile", revision=self.rev, frames=10000, error=True)
            self.call("profile", revision=self.rev, size="8x8", error=True)
            run.return_value = subprocess.CompletedProcess([], 0, stdout=b"", stderr=b"")
            self.call("profile", **args, error=True)

    def test_review_lifecycle_is_confined_and_detects_drift(self):
        old = self.scene.read_bytes()
        token = self.freeze(shot="wide", focus_id=1)
        self.assertEqual(self.call("history", baselines=True)["baselines"], [token])
        self.assertEqual(self.call("history", baselines=True, before=token)["baselines"], [])
        self.call("history", before=token, error=True)
        self.assertEqual(self.call("history")["snapshots"], [])
        self.assertEqual(self.call("inspect"), self.base)
        self.render.return_value = sample_png([(20, 32, (255, 255, 255, 255))])
        result = self.call("compare", baseline=token, operations=[dict(op="edit", id=1, height=28)],
                           revision=self.rev, include_image=False)
        self.assertEqual(result["camera"], {"shot": "wide", "focus_id": 1})
        self.assertEqual(result["changed_pixels"], 1)
        self.assertEqual(result["changes"]["edited"][0]["id"], 1)
        self.assertEqual(self.scene.read_bytes(), old)
        self.assertFalse(result["dependencies_changed"])
        for bad in [dict(tolerance=True), dict(max_changed_pixels=360001), dict(shot="plan")]:
            self.call("compare", baseline=token, error=True, **bad)
        self.call("compare", baseline="../other", error=True)
        folder = self.root / ".mcp-baselines"
        path = folder / token
        path.write_bytes(path.read_bytes() + b"forged")
        self.call("compare", baseline=token, error=True)
        self.call("merge", revision=self.rev, baseline=token, operations=[ADD], error=True)
        moved = self.tmp / "other"
        folder.rename(moved)
        folder.symlink_to(moved)
        self.call("compare", baseline=token, error=True)
        self.call("baseline", revision=self.rev, error=True)
        self.assertEqual([moved / token], list(moved.iterdir()))

    def test_disjoint_rebase_preserves_peer_ids_and_fields(self):
        token = self.freeze()
        peer = self.call("patch", revision=self.rev, operations=[
            dict(op="edit", id=1, height=48), dict(op="light", sun=8),
            dict(op="material", slot=0, metallic=6), ADD])
        args = dict(baseline=token, revision=peer["revision"], operations=[
            dict(op="edit", id=1, yaw=203), dict(op="light", cover=1),
            dict(op="material", slot=0, roughness=5), dict(ADD, x=-208)])
        self.assertEqual(self.call("merge", dry_run=True, **args)["added_ids"], [4])
        self.assertEqual(self.call("inspect"),
                         {k: v for k, v in peer.items() if k in self.base})
        data = self.call("merge", **args)
        self.assertEqual([p["id"] for p in data["instances"]], [1, 2, 3, 4])
        self.assertEqual(data["instances"][0]["height"], 48)
        self.assertEqual(data["instances"][0]["yaw"], 203)
        self.assertEqual((data["light"]["sun"], data["light"]["cover"]), (8, 1))
        self.assertEqual((data["assets"][0]["metallic"], data["assets"][0]["roughness"]), (6, 5))
        self.assertEqual(data["changes_since_base"]["added"][0]["id"], 3)
        self.assertEqual(data["base_revision"], self.rev)
        self.assertEqual(self.call("merge", error=True, **args)["structuredContent"]["error"], "stale_revision")
        same = self.call("merge", revision=data["revision"], baseline=token,
                         operations=[dict(op="edit", id=1, height=48)])
        self.assertTrue(same["unchanged"])
        self.assertEqual(len(self.call("history")["snapshots"]), 2)

    def test_merge_conflicts_are_bounded_and_never_render_or_publish(self):
        token = self.freeze()
        peer = self.call("patch", revision=self.rev, operations=[
            dict(op="edit", id=1, height=48), dict(op="light", sun=8),
            dict(op="material", slot=0, metallic=6), dict(op="remove", id=2), ADD])
        self.render.reset_mock()
        args = dict(baseline=token, revision=peer["revision"], error=True)
        report = self.call("merge", **args, operations=[
            dict(op="edit", id=1, height=41), dict(op="edit", id=2, yaw=4),
            dict(op="remove", id=1), dict(op="edit", id=3, height=60),
            dict(op="light", sun=5), dict(op="material", slot=0, metallic=9)])["structuredContent"]
        self.assertEqual(report["error"], "merge_conflict")
        conflicts = report["conflicts"]
        self.assertEqual(len(conflicts), 6)
        self.assertEqual(conflicts[0]["current"], 48)
        self.assertEqual([c["reason"] for c in conflicts[1:4]],
                         ["removed_by_peer", "edited_by_peer", "absent_from_base"])
        self.assertEqual([c["field"] for c in conflicts[4:]], ["sun", "metallic"])
        huge = self.call("merge", **args, operations=[dict(op="light", sun=5)] * 128)["structuredContent"]
        self.assertEqual(len(huge["conflicts"]), 64)
        self.assertTrue(huge["more"])
        self.render.assert_not_called()
        self.assertEqual(self.call("history")["snapshots"], [peer["snapshot"]])
        asset = self.call("add_asset", revision=peer["revision"], asset="rowboat")
        changed = self.call("merge", error=True, revision=asset["revision"], baseline=token, operations=[ADD])
        self.assertEqual(changed["structuredContent"]["conflicts"][0]["reason"], "manifest_or_models_changed")

    def test_baseline_and_merge_recheck_revision_after_renderer(self):
        token = self.freeze()
        for action in ["baseline", "compare", "merge", "diagnose"]:
            self.render.side_effect = lambda *a: (self.scene.write_bytes(self.scene.read_bytes()), sample_png())[1]
            args = {"baseline": token} if action in ("compare", "merge") else {}
            if action == "merge":
                # Keep a fresh base for a still-positional legacy scene.
                self.render.side_effect = None
                args.update(baseline=self.freeze(), operations=[ADD])
                self.render.side_effect = lambda *a: (self.scene.write_bytes(self.scene.read_bytes()), sample_png())[1]
            rev = self.call("inspect")["revision"]
            report = self.call(action, revision=rev, error=True, **args)["structuredContent"]
            self.assertEqual(report["error"], "stale_revision")
        self.assertFalse((self.root / ".mcp-history").exists())
        self.assertEqual(len(self.call("history", baselines=True)["baselines"]), 2)
        self.assertFalse([p for p in self.library.iterdir() if p.name.startswith((".mcp-", ".parallax-work-"))])

    def test_diagnose_invalid_content_and_gate_sequence(self):
        self.meta.write_text(json.dumps({**json.loads(self.meta.read_bytes()), "play": "circuit"}))
        token = self.freeze()
        rev = self.call("inspect")["revision"]
        warning = self.call("diagnose", operations=[dict(op="edit", id=2, x=-218, z=1202)])
        self.assertEqual(warning["status"], "warning")
        self.assertEqual([s["code"] for s in warning["issues"]], ["shared_center", "gate_spacing"])
        proposal = self.call("diagnose", operations=[dict(op="remove", id=2)])
        self.assertEqual(proposal["stage"], "patch")
        peer = self.call("patch", revision=rev, operations=[ADD])
        failed = self.call("merge", revision=peer["revision"], baseline=token, operations=[ADD], error=True)
        self.assertEqual(failed["structuredContent"]["conflicts"][0]["reason"], "gate_sequence_changed")
        self.scene.write_bytes(b"garbage")
        self.assertEqual(self.call("diagnose")["stage"], "load")

    def test_salvage_creation_bounds(self):
        for name, value in [("circuit", 2), ("salvage", 0), ("salvage", 6), ("salvage", True)]:
            self.call("create", project="cargo", template=name, mass=value, error=True)
        self.assertFalse((self.library / "cargo").exists())
        self.render.assert_not_called()
        data = self.call("create", project="cargo", template="salvage", mass=1)
        self.assertEqual(data["salvage"], dict(depot=1, pods=[2, 3], mass=1))

    def test_salvage_component_references(self):
        raw = json.loads(self.meta.read_bytes())

        def save(**components):
            self.meta.write_text(json.dumps({**raw, "play": "salvage", "salvage": components}))

        good = dict(depot=1, pods=[2], mass=3)
        for bad in [dict(mass=0), dict(mass=6), dict(pods=[True]), dict(pods=[1]), dict(pods=[3]),
                    dict(pods=[2, 2]), dict(pods=[]), dict(unexpected=8)]:
            save(**{**good, **bad})
            self.call("inspect", error=True)
        save(**good)
        data = self.call("inspect")
        self.assertEqual(data["salvage"], good)
        rev = data["revision"]
        self.call("patch", revision=rev, operations=[dict(op="remove", id=2)], error=True)
        self.call("patch", revision=rev, operations=[dict(op="edit", id=2, x=-218, z=1213)], error=True)
        with patch.object(subprocess, "run") as run, patch.object(project, "screenshot", return_value=b"image"):
            run.return_value = subprocess.CompletedProcess([], 0, stderr=b"Course complete | 1/1 | 250 points | 801 ticks\n")
            self.assertEqual(self.call("playtest")["score"], 250)
            self.assertEqual(run.call_args.args[0][1], "--salvage-replay")
            run.return_value = subprocess.CompletedProcess([], 0, stderr=b"Course complete | 1/1 | 500 points | 801 ticks\n")
            self.call("playtest", error=True)
        self.assertEqual(self.call("inspect"), data)

    def test_stdio_opt_in_and_notifications(self):
        client = Stdio(self, self.library)
        tools = client.send(request("tools/list"))["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, set(project.TOOLS))
        self.assertEqual(client.send(request("tools/call", name="list_models"))["error"]["code"], -32602)
        msg = tool("create", project="ignored")
        del msg["id"]
        print(json.dumps(msg), file=client.p.stdin)
        self.assertEqual(client.call("list")["structuredContent"]["projects"], ["test"])
        self.assertEqual(client.call("inspect", project="test")["structuredContent"], self.base)
        self.root.rename(self.library / "FromHub")
        self.assertEqual(client.call("list")["structuredContent"]["projects"], ["FromHub"])
        with patch.dict(os.environ, PARALLAX_PROJECTS=""):
            server = bridge.Server()
            server.handle(request("initialize"))
            self.assertTrue(server.handle(tool("list"))["result"]["isError"])
            self.assertNotIn("create_layout", server.tools)

    def test_batch_dry_run_snapshots_and_monotone_ids(self):
        ops = [dict(op="edit", id=2, yaw=22), dict(op="remove", id=1), ADD,
               dict(op="material", slot=0, roughness=3, metallic=7),
               dict(op="light", exposure=-2, cover=9)]
        before = self.scene.read_bytes()
        dry = self.call("patch", revision=self.rev, operations=ops, dry_run=True)
        self.assertEqual(dry["added_ids"], [3])
        self.assertEqual(self.scene.read_bytes(), before)
        self.assertFalse((self.root / ".mcp-history").exists())
        new = self.call("patch", revision=self.rev, operations=ops)
        self.assertEqual({k: new[k] for k in ("changes", "counts", "next_id")}, {k: dry[k] for k in ("changes", "counts", "next_id")})
        self.assertEqual([x["id"] for x in new["instances"]], [2, 3])
        self.assertEqual(new["instances"][0]["yaw"], 22)
        self.assertEqual(new["assets"][0]["roughness"], 3)
        self.assertEqual(new["light"]["cover"], 9)
        self.assertTrue(self.scene.read_bytes().startswith(b"PARALLAX 4\n"))
        self.assertEqual(self.call("history")["snapshots"], [new["snapshot"]])
        stale = self.call("patch", revision=self.rev, operations=[ADD], error=True)
        self.assertEqual(stale["structuredContent"], {"error": "stale_revision", "revision": new["revision"]})
        undo = self.call("revert", revision=new["revision"], snapshot=new["snapshot"])
        self.assertEqual(undo["instances"], self.base["instances"])
        self.assertEqual(undo["next_id"], 4)
        redo = self.call("revert", revision=undo["revision"], snapshot=undo["snapshot"])
        self.assertEqual(redo["instances"], new["instances"])
        self.assertNotEqual(redo["revision"], new["revision"])
        self.assertEqual(self.call("patch", revision=redo["revision"], operations=[ADD])["added_ids"], [4])

    def test_a_change_returns_what_changed_and_not_the_scene(self):
        """An agent pays for every byte it reads, and a scene grows. The result of one edit must not."""
        def patch(revision, *ops):
            result = self.server.handle(tool("patch", project="test", revision=revision, operations=list(ops)))["result"]
            return result["structuredContent"], len(result["content"][0]["text"])

        small, size = patch(self.rev, dict(op="edit", id=2, yaw=22))
        self.assertEqual(small["changes"], {"edited": [{"id": 2, "fields": {"yaw": [self.base["instances"][1]["yaw"], 22]}}]})
        self.assertFalse(small.keys() & {"instances", "assets", "light", "game"})
        crowd, _ = patch(small["revision"], *[dict(ADD, x=-200 + n) for n in range(40)])
        self.assertEqual((len(crowd["changes"]["added"]), crowd["counts"]["placements"], crowd["next_id"]), (40, 42, 43))
        last, later = patch(crowd["revision"], dict(op="edit", id=2, yaw=23))
        self.assertLess(later, size + 20)
        self.assertLess(later, 500)
        gone, _ = patch(last["revision"], dict(op="remove", id=3), dict(op="light", sun=3), dict(op="material", slot=0, roughness=3))
        self.assertEqual(gone["changes"]["removed"], [3])
        self.assertEqual(gone["changes"]["light"]["sun"][1], 3)
        self.assertEqual(gone["changes"]["materials"][0]["fields"]["roughness"][1], 3)

    def test_invalid_batches_are_atomic(self):
        for ops in [[], [ADD] * 513, [None], [{"op": []}], [dict(ADD, slot=2)],
                    [dict(ADD, x=True)], [dict(ADD, id=4)], [dict(ADD, yaw=360)],
                    [dict(op="light")], [dict(op="light", sun=11)], [dict(op="edit", id=2)],
                    [dict(op="material", slot=0, roughness=-2)],
                    [ADD, dict(op="remove", id=12)], [dict(op="delete")]]:
            self.call("patch", revision=self.rev, operations=ops, error=True)
        for args in [{}, {"revision": None}, {"revision": self.rev, "dry_run": "yes"},
                     {"revision": self.rev, "unknown": False}]:
            self.call("patch", operations=[ADD], error=True, **args)
        self.render.assert_not_called()
        self.render.side_effect = ValueError("No land")
        self.call("patch", revision=self.rev, operations=[ADD], error=True)
        self.assertEqual(self.base, self.call("inspect"))
        self.assertEqual(self.call("history")["snapshots"], [])
        self.assertEqual([self.root], list(self.library.iterdir()))

    def test_external_update_during_render_and_failed_commit(self):
        changed = b"PARALLAX 1\n2 3 4\n"
        self.render.side_effect = lambda *_: self.scene.write_bytes(changed)
        result = self.call("patch", revision=self.rev, operations=[ADD], error=True)
        self.assertEqual(result["structuredContent"]["error"], "stale_revision")
        self.assertEqual(self.scene.read_bytes(), changed)
        self.render.side_effect = None
        with patch.object(os, "replace", side_effect=OSError("interrupted")):
            self.call("patch", revision=self.call("inspect")["revision"], operations=[ADD], error=True)
            self.call("add_asset", revision=self.call("inspect")["revision"], asset="rowboat", error=True)
        self.assertFalse(list((self.root / "models").glob("rowboat*")))
        self.assertEqual(self.scene.read_bytes(), changed)
        self.assertEqual(self.call("history")["snapshots"], [])

    def test_asset_changes_invalidate_revisions_and_links_block_export(self):
        model = self.root / "models/lookout.glb"
        model.write_bytes(model.read_bytes())
        self.call("patch", operations=[ADD], revision=self.rev, error=True)
        revision = self.call("inspect")["revision"]
        self.assertNotEqual(revision, self.rev)
        directory = self.tmp / "other"
        directory.mkdir()
        (self.root / "builds").symlink_to(directory)
        with patch.object(project, "export") as run:
            self.call("export", revision=revision, error=True)
            run.assert_not_called()
        self.assertEqual(list(directory.iterdir()), [])
        # A sparse oversized model must fail before copying or rendering.
        with model.open("r+b") as stream:
            stream.truncate((128 << 20) + 1)
        self.call("preview", error=True)
        self.render.assert_not_called()

    def test_grid_vista_default_on_populated_projects_and_focus_override(self):
        request_edit = dict(author="Crew 7", task="Move lookout", operations=[dict(op="edit", id=2, x=880)])
        self.call("propose", revision=self.rev, **request_edit)
        self.assertEqual(self.render.call_args.args[2], {"shot": "wide", "lit": True})
        project = self.call("create", project="blocks")
        scene = self.call("patch", project="blocks", revision=project["revision"],
                          operations=[dict(ADD, x=810, z=0), dict(ADD, x=850, z=0)])
        for args, expected in [({}, {"shot": "vista"}), ({"focus_id": 1}, {"shot": "wide", "focus_id": 1}),
                               ({"shot": "plan"}, {"shot": "plan"})]:
            self.call("propose", project="blocks", revision=scene["revision"], **request_edit, **args)
            self.assertEqual(self.render.call_args.args[2], {**expected, "lit": True})

    def test_grid_creation_rejects_mixed_samples_and_preserves_legacy_world(self):
        for template in ("harbor", "circuit", "salvage", "tempest"):
            self.call("create", project="bad", world="grid", template=template, error=True)
            self.assertFalse((self.library / "bad").exists())
        original = json.loads(self.meta.read_bytes())
        del original["world"]
        self.meta.write_text(json.dumps(original))
        self.assertEqual(self.call("inspect")["world"], "aster")
        self.meta.write_text(json.dumps(dict(original, world="grid", play="circuit")))
        self.call("inspect", error=True)

    def test_terrain_uses_project_world_and_circuit_order(self):
        doc = {**json.loads(self.meta.read_bytes()), "play": "circuit", "world": "rime"}
        self.meta.write_text(json.dumps(doc))
        current = self.call("inspect")
        self.assertEqual(current["play"], "circuit")
        self.call("patch", revision=current["revision"], operations=[dict(op="remove", id=1)], error=True)
        args = {"x": -218, "z": 1202, "step": 20}
        data = {**args, "world": "rime", "seed": 731, "sites": [
            dict(x=-218, z=1202, dry=True, height=4.07, relief=0.7)]}
        with patch.object(subprocess, "run") as run:
            for extra in [{"step": 0}, {"z": -1851}, {"world": "aster"}, {"x": False}]:
                self.call("sites", **{**args, **extra}, error=True)
            self.call("sites", **args, revision=self.rev, error=True)
            run.assert_not_called()
            for raw in [b"{}", b"!" * 32769, b'{"sites": 0}', json.dumps(dict(data, seed=0)).encode()]:
                run.return_value = subprocess.CompletedProcess([], 0, raw)
                self.call("sites", **args, error=True)
            run.return_value = subprocess.CompletedProcess([], 0, json.dumps(data).encode())
            self.assertTrue(self.call("sites", **args)["sites"][0]["dry"])
            self.assertEqual(run.call_args.args[0][1:], ["--sites", "rime", "-218", "1202", "20"])
        self.render.assert_not_called()

    def test_site_audit_rejects_bad_dimensions_untrusted_reports_and_stale_results(self):
        area = dict(low=0.5, high=2, grade=0.5, flooded=False, steep=False, blocker=0, clear=True)
        report = dict(world="aster", seed=42, id=1, length=8, width=2, half_x=2, half_z=3,
                      footprint=area, approach=area)
        with patch.object(subprocess, "run") as run:
            for bad in [{"id": 0}, {"id": 99}, {"length": 49}, {"width": False}, {"world": "aster"},
                        {"revision": "0" * 64}, {"operations": [dict(op="remove", id=1)]}]:
                self.call("audit_site", **{"id": 1, **bad}, error=True)
            run.assert_not_called()
            for change in [{"world": "rime"}, {"id": True}, {"half_x": 0}, {"extra": "unexpected"},
                           *({"approach": {**area, **bad}} for bad in
                             [{"grade": float("inf")}, {"low": 3}, {"steep": True}, {"blocker": 1},
                              {"blocker": 99}, {"clear": False}, {"flooded": 0}])]:
                run.return_value = subprocess.CompletedProcess([], 0, json.dumps({**report, **change}).encode())
                self.call("audit_site", id=1, error=True)
            for failed, raw in [(1, b""), (0, b"!"), (0, b" " * 4097)]:
                run.return_value = subprocess.CompletedProcess([], failed, raw)
                self.call("audit_site", id=1, error=True)

            def change_during_audit(cmd, **kwargs):
                self.assertEqual(cmd[1:6], ["--audit-site", "aster", "1", "8", "2"])
                self.assertNotEqual(cmd[6], self.scene)
                self.assertTrue(cmd[6].read_bytes().startswith(b"PARALLAX 4"))
                self.scene.write_bytes(self.scene.read_bytes() + b"\n")
                return subprocess.CompletedProcess([], 0, json.dumps(report).encode())

            run.side_effect = change_during_audit
            conflict = self.call("audit_site", id=1, revision=self.rev, error=True)
            self.assertEqual(conflict["structuredContent"]["error"], "stale_revision")
        self.render.assert_not_called()
        self.assertFalse((self.root / ".mcp-history").exists())

    @unittest.skipUnless((SDK / "bin" / ("survey" + project.EXT)).is_file(), "Build bin/survey")
    def test_stdio_site_audit_reads_real_glbs_and_stages_private_placements_on_rime(self):
        self.meta.write_text(json.dumps({**json.loads(self.meta.read_bytes()), "world": "rime"}))
        before = self.call("inspect")
        original = self.scene.read_bytes()
        self.assertTrue(original.startswith(b"PARALLAX 2"))
        with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1"):
            client = Stdio(self, self.library)

        def audit(**args):
            result = client.call("audit_site", project="test", revision=before["revision"], **args)
            self.assertFalse(result.get("isError"), result)
            return result["structuredContent"]

        existing = audit(id=1)
        self.assertEqual(existing["seed"], 731)
        self.assertFalse(existing["proposed"])
        move = dict(op="edit", id=1, x=-218, z=1208, height=3, yaw=20)
        add = dict(ADD, height=8, slot=1)
        ident = before["next_id"]
        check = audit(id=ident, operations=[move, add])
        self.assertEqual(check["added_ids"], [ident])
        self.assertTrue(check["proposed"] and check["footprint"]["clear"])
        self.assertAlmostEqual(check["half_x"], 1.7593565, places=5)
        self.assertAlmostEqual(check["footprint"]["low"], 3.9552, places=3)
        self.assertEqual(check["approach"]["blocker"], 1)
        self.assertFalse(check["approach"]["clear"])
        shorter = audit(id=ident, operations=[move, add], length=2, width=1)
        self.assertTrue(shorter["approach"]["clear"])
        water = audit(id=ident, operations=[dict(add, x=0, z=1850)])
        self.assertTrue(water["footprint"]["flooded"])
        self.assertEqual(self.call("inspect"), before)
        self.assertEqual(self.scene.read_bytes(), original)
        self.assertFalse((self.root / ".mcp-history").exists())
        self.assertFalse([p for p in self.library.iterdir() if p.name.startswith((".mcp-", ".parallax-work-"))])
        self.render.assert_not_called()

    def test_playtest_timeouts_invalid_proof_and_concurrent_change(self):
        self.call("playtest", revision=self.rev, error=True)
        self.meta.write_text(json.dumps({**json.loads(self.meta.read_bytes()), "play": "circuit"}))
        rev = self.call("inspect")["revision"]
        with patch.object(subprocess, "run") as run:
            run.side_effect = subprocess.TimeoutExpired([], 45)
            result = self.call("playtest", revision=rev)
            self.assertEqual(result["status"], "inconclusive")
            self.assertEqual(result["reason"], "process_timeout")
            self.assertEqual(run.call_args.kwargs["timeout"], 45)
            self.assertEqual(run.call_args.args[0][1], "--circuit-replay")
            run.side_effect = None
            run.return_value = subprocess.CompletedProcess([], 1, stderr=b"Course timed out.\n")
            self.assertEqual(self.call("playtest")["reason"], "course_timeout")
            proposed = self.call("playtest", revision=rev, operations=[ADD])
            self.assertEqual(proposed["added_ids"], [3])
            self.assertTrue(proposed["proposed"])
            self.assertEqual(proposed["total"], 3)
            self.assertEqual(self.call("inspect")["revision"], rev)
            for proof in (b"", b"Course complete | 1/2 | 100 points | 480 ticks\n"):
                run.return_value = subprocess.CompletedProcess([], 0, stderr=proof)
                self.call("playtest", error=True)
        with patch.object(project, "playtest") as pilot:
            def race(_, stage):
                self.assertFalse((stage.root / "main.blood").exists())
                self.scene.write_bytes(self.scene.read_bytes().replace(b"0 5 6", b"2 5 6"))
                return {"status": "complete"}, None
            pilot.side_effect = race
            result = self.call("playtest", revision=rev, error=True)
            self.assertEqual(result["structuredContent"]["error"], "stale_revision")
        self.assertFalse((self.root / ".mcp-history").exists())

    def test_nonproject_names_links_and_existing_destinations(self):
        private = self.library / "private"
        private.mkdir()
        (self.library / "alias").symlink_to(self.root)
        for invalid in ("alias", "private", "test", ".", "../outside", "bad/name", "", None, 0):
            self.call("create", project=invalid, error=True)
            if invalid != "test":
                self.call("inspect", project=invalid, error=True)
        self.assertEqual(self.call("list")["projects"], ["test"])
        self.assertEqual(list(private.iterdir()), [])
        mirror = self.tmp / "alias"
        mirror.symlink_to(self.library)
        for folder in ("", "..", str(mirror), str(mirror / "test")):
            with self.assertRaises(ValueError):
                project.call(SDK, folder, "project_list", {})
        self.call("revert", revision=self.rev, snapshot="../bad.pxs", error=True)
        (self.root / ".mcp-history").symlink_to(private)
        self.call("patch", revision=self.rev, operations=[ADD], error=True)
        self.assertEqual(self.base, self.call("inspect"))
        self.assertEqual(list(private.iterdir()), [])

    def test_manifest_paths_versions_and_bounded_data(self):
        initial = self.meta.read_bytes()
        doc = json.loads(initial)
        for extras in [{"model": "../out.glb"}, {"scene": "/tmp/scene.pxs"}, {"schema": True},
                       {"asset3": "models/lookout.glb"}, {"asset8": "models/lookout.glb"},
                       {"asset02": "models/lookout.glb"}, {"asset2": []}, {"world": "bad"},
                       {"look": False}, {"scene": "x/../scene.pxs"}, {"second": "x\\y.glb"}]:
            self.meta.write_text(json.dumps({**doc, **extras}))
            self.call("inspect", error=True)
        for raw in (initial[:-2] + b',"schema":1}', initial + b" " * 65536):
            self.meta.write_bytes(raw)
            self.call("inspect", error=True)
        self.meta.write_bytes(initial)
        for raw in [b"PARALLAX 2\n0 3 8\n", b"P" * 16385, b"", b"PARALLAX 4\n0 3 8 2\n",
                    b"PARALLAX 1\n0 3 8\n" + b"0 0 1 0\n" * 17]:
            self.scene.write_bytes(raw)
            self.call("inspect", error=True)
        self.scene.write_bytes(b"PARALLAX 3\n0 3 8 7 -1 -1 4\n")
        self.assertEqual(self.call("inspect")["assets"][1]["metallic"], 4)
        for target in (self.scene, self.meta, self.root / "models/lookout.glb", self.root / "models"):
            moved = self.tmp / "moved"
            target.rename(moved)
            target.symlink_to(moved)
            self.call("inspect", error=True)
            target.unlink()
            moved.rename(target)
        (self.tmp / "link").hardlink_to(self.scene)
        self.call("inspect", error=True)
        self.render.assert_not_called()

    def test_slot_addition_binding_history_and_stable_scripting_data(self):
        # No project-local script may participate in preview or publication.
        (self.root / "player.py").write_text("raise SystemExit(17)")
        initial = self.meta.read_bytes()
        for args in ({"asset": "../model"}, {"asset": "rowboat", "seed": 2},
                     {"asset": "forge_station", "stories": 4}):
            self.call("add_asset", revision=self.rev, error=True, **args)
        self.call("add_asset", revision=self.rev, asset="rowboat", dry_run=True)
        self.assertEqual(self.meta.read_bytes(), initial)
        new = self.call("add_asset", revision=self.rev, asset="rowboat")
        self.assertEqual(new["added_slot"], 2)
        model = self.root / new["assets"][-1]["model"]
        self.assertEqual(model.read_bytes(), (SDK / "models/rowboat.glb").read_bytes())
        used = self.call("patch", revision=new["revision"], operations=[dict(ADD, slot=2)])
        self.call("revert", revision=used["revision"], snapshot=new["snapshot"], error=True)
        scene = self.call("revert", revision=used["revision"], snapshot=used["snapshot"])
        original = self.call("revert", revision=scene["revision"], snapshot=new["snapshot"])
        self.assertEqual(self.meta.read_bytes(), initial)
        self.assertTrue(model.exists())
        redo = self.call("revert", revision=original["revision"], snapshot=original["snapshot"])
        self.assertEqual(redo["assets"], new["assets"])

    def test_placement_capacity_id_bound_and_corruption(self):
        self.scene.write_bytes(b"PARALLAX 1\n0 3 8\n")
        full = self.call("patch", revision=self.call("inspect")["revision"], operations=[ADD] * 128)
        self.assertEqual(full["added_ids"], list(range(1, 129)))
        # Outside of games the next one makes a large world. test_world_tools has the rest.
        self.assertEqual(self.call("patch", revision=full["revision"], operations=[ADD])["counts"]["in_the_world"], 128)
        self.call("revert", revision=self.call("inspect")["revision"], snapshot=self.call("history")["snapshots"][0])
        header = b"PARALLAX 4\n0 3 8 3" + b" -1 -1" * 8 + b"\n"
        obj = b"0 0 1 0 0 1\n"
        for rows in (obj * 2, b"0 0 1 0 0 3\n", b"0 0 1 0 2 1\n"):
            self.scene.write_bytes(header + rows)
            self.call("inspect", error=True)
        self.scene.write_bytes(header.replace(b" 3 -1", b" 2147483647 -1"))
        self.call("patch", revision=self.call("inspect")["revision"], operations=[ADD], error=True)


@unittest.skipUnless(GL and os.name == "posix", "Set PARALLAX_MCP_GL_TEST=1 on a native POSIX host")
class PlayerIntegration(unittest.TestCase):
    def test_team_approval_and_fixed_profile(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        designer, artist = Stdio(self, library), Stdio(self, library)
        root = library / "team"

        def run(client, name, **args):
            result = client.call(name, project=root.name, **args)
            self.assertFalse(result.get("isError"), result["content"][0])
            return result["structuredContent"]

        def dashboard(*args):
            result = subprocess.run([sys.executable, "-I", "-B", SDK / "tools/team.py", root, *args],
                                    cwd=library, capture_output=True, timeout=30)
            header, newline, image = result.stdout.partition(b"\n")
            self.assertEqual(result.returncode, 0, (header, result.stderr))
            self.assertEqual(newline, b"\n")
            return header.decode("ascii").split("\t"), image

        original = run(designer, "create", template="harbor", world="rime")
        rev = original["revision"]
        self.assertEqual(dashboard("show", "0", "--image")[0][-1], "empty")
        operations = [dict(op="edit", id=2, height=28, yaw=340)]
        draft = run(artist, "propose", author="Scenery", task="Raise lookout", revision=rev,
                    shot="wide", focus_id=1, operations=operations)
        token = draft["token"]
        self.assertEqual(run(designer, "inspect"), original)
        self.assertEqual(json.loads(dashboard("inspect", token)[1])["operations"], operations)
        self.assertEqual(run(designer, "proposals")["pending"][0]["token"], token)
        peer = run(designer, "patch", revision=rev, operations=[dict(op="edit", id=1, yaw=52)])
        reviewed = run(artist, "review", token=token, difference=True)
        self.assertEqual(reviewed["state"], "rebased")
        self.assertGreater(reviewed["difference"]["changed_pixels"], 0)
        header, image = dashboard("show", "0", "--image")
        self.assertEqual(header, ["OK", "0", "1", token, peer["revision"], "Scenery", "Raise lookout",
                                  "edit #2 height 28, yaw 340", "rebased"])
        project.review.rgb(image)
        diff_header, strip = dashboard("show", "0", "--panel")
        self.assertEqual(diff_header, [*header[:7], "1 action / edit #2 height 28, yaw 340", "rebased"])
        self.assertEqual(struct.unpack(">II", strip[16:24]), (2400, 450))
        profile = run(artist, "profile", revision=peer["revision"], frames=30, size="800x450", shot="wide",
                      quality="low", focus_id=1, operations=operations, budget_ms=16)
        self.assertEqual(profile["frames"], 30)
        self.assertGreater(profile["mean_stage_ms"]["draw"], 0)
        self.assertTrue(profile["proposed"])
        self.assertEqual(profile["within_budget"], profile["frame_ms"]["p95"] <= 16)
        self.assertEqual(run(artist, "inspect")["revision"], peer["revision"])
        self.assertEqual(dashboard("approve", token, peer["revision"])[0][0], "OK")
        after = run(artist, "inspect")
        self.assertEqual(after["instances"][0]["yaw"], 52)
        self.assertEqual(after["instances"][1]["height"], 28)
        journal = run(artist, "proposals")
        self.assertFalse(journal["pending"])
        self.assertEqual(journal["recent"][0]["decision"], "approved")
        self.assertEqual(journal["recent"][0]["snapshot"], run(designer, "history")["snapshots"][0])
        self.assertEqual(dashboard("show", "0", "--image")[1], b"")

    def test_tempest_roles_weather_and_qa_pilot(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        a = Stdio(self, library)

        def run(name, **args):
            result = a.call(name, project="quay", **args)
            self.assertFalse(result.get("isError"), result["content"][0])
            return result["structuredContent"]

        scene = run("create", template="tempest")
        rev = scene["revision"]
        self.assertEqual((scene["world"], scene["play"]), ("rime", "tempest"))
        self.assertEqual(set(scene["tempest"]), set(project.TEMPEST))
        for role, ident in scene["tempest"].items():
            self.assertEqual(run("query", role=role)["matches"][0]["id"], ident)
        self.assertGreater(run("query", role="scenery")["count"], 0)
        bad = a.call("propose", project="quay", author="Scenery", task="Remove keeper", revision=rev,
                     operations=[dict(op="remove", id=scene["tempest"]["keeper"])])
        self.assertTrue(bad.get("isError"))
        self.assertFalse(run("proposals")["pending"])
        run("preview", shot="play", revision=rev, weather=88, safe_fx=True)
        edits = [dict(op="light", exposure=3)]
        proof = run("playtest", revision=rev, operations=edits)
        self.assertTrue(proof["proposed"])
        self.assertEqual(proof["status"], "complete", proof)
        self.assertEqual((proof["completed"], proof["total"], proof["score"]), (5, 5, 500))
        self.assertGreater(proof["ticks"], 0)
        self.assertEqual(run("inspect"), scene)
        run("propose", author="Light", task="Exposure test", revision=rev,
            operations=edits, include_image=False)
        player = library / run("export", revision=rev)["player"]
        built = player.parent.parent
        manifest = json.loads((built / "project/parallax.json").read_bytes())
        self.assertEqual(manifest["tempest"], scene["tempest"])
        self.assertIn("beacon", (built / "PLAY.txt").read_text())
        self.assertFalse((built / "project" / team.BOARD).exists())

    def test_salvage_replay_component_safety_and_export(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        a = Stdio(self, library)

        def run(name, **args):
            result = a.call(name, project="player", **args)
            self.assertFalse(result.get("isError"), result["content"][0])
            return result["structuredContent"]

        created = run("create", template="salvage", mass=5)
        revision = created["revision"]
        self.assertEqual(created["play"], "salvage")
        self.assertEqual(created["salvage"], {"depot": 1, "pods": [2, 3], "mass": 5})
        token = run("baseline", shot="play", revision=revision)["baseline"]
        invalid = a.call("merge", project="player", baseline=token, revision=revision,
                         operations=[dict(op="remove", id=2)])
        self.assertTrue(invalid.get("isError"))
        self.assertEqual(run("inspect"), created)
        proof = run("playtest", revision=revision)
        self.assertEqual(proof["status"], "complete", proof)
        self.assertEqual((proof["completed"], proof["total"], proof["score"]), (2, 2, 500))
        self.assertGreater(proof["ticks"], 0)
        player = library / run("export", revision=revision)["player"]
        packaged = player.parent.parent / "project"
        manifest = json.loads((packaged / "parallax.json").read_bytes())
        self.assertEqual(manifest["play"], "salvage")
        self.assertEqual(manifest["salvage"], created["salvage"])
        self.assertIn("tow", (packaged.parent / "PLAY.txt").read_text())
        self.assertFalse((packaged / ".mcp-baselines").exists())

    def test_visual_review_merge_and_diagnosis(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        a, b = Stdio(self, library), Stdio(self, library)

        def run(client, name, **args):
            result = client.call(name, project="review", **args)
            self.assertFalse(result.get("isError"), result["content"][0])
            return filled(result["structuredContent"], lambda: client.call("inspect", project="review"))

        approved = run(a, "create", template="harbor")
        revision = approved["revision"]
        token = run(a, "baseline", revision=revision, shot="wide", focus_id=1)["baseline"]
        same = run(b, "compare", revision=revision, baseline=token, tolerance=0, include_image=False)
        self.assertEqual(same["changed_pixels"], 0)
        self.assertTrue(same["passed"])
        ops = [dict(op="light", exposure=6)]
        result = b.call("compare", project="review", revision=revision, baseline=token, operations=ops)
        self.assertFalse(result.get("isError"), result["content"][0])
        delta = result["structuredContent"]
        self.assertFalse(delta["passed"])
        self.assertGreater(delta["changed_pixels"], 0)
        self.assertEqual(delta["changes"]["light"], {"exposure": [0, 6]})
        self.assertEqual(delta["camera"], {"shot": "wide", "focus_id": 1})
        strip = base64.b64decode(result["content"][1]["data"], validate=True)
        self.assertEqual(struct.unpack(">II", strip[16:24]), (2400, 450))
        self.assertEqual(run(a, "inspect"), approved)
        peer = run(a, "patch", revision=revision, operations=[dict(op="edit", id=1, yaw=53)])
        merged = run(b, "merge", baseline=token, revision=peer["revision"], operations=ops)
        seen = run(a, "inspect")
        self.assertEqual((seen["revision"], seen["instances"][0]["yaw"], seen["light"]["exposure"]), (merged["revision"], 53, 6))
        conflict = a.call("merge", project="review", revision=merged["revision"], baseline=token,
                          operations=[dict(op="edit", id=1, yaw=87)])
        self.assertTrue(conflict.get("isError"))
        self.assertEqual(conflict["structuredContent"]["error"], "merge_conflict")
        self.assertEqual(run(a, "diagnose")["status"], "ok")
        failed = run(a, "diagnose", operations=[dict(ADD, x=1850, z=1850)])
        self.assertEqual(failed["status"], "invalid", failed)
        self.assertEqual(failed["issues"][0]["code"], "wet_site")
        self.assertEqual(failed["issues"][0]["id"], approved["next_id"])
        self.assertEqual(run(a, "inspect")["revision"], merged["revision"])

    def test_circuit_terrain_and_export(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        a = Stdio(self, library)
        result = a.call("create", project="race", template="circuit", world="rime")
        self.assertFalse(result.get("isError"), result["content"][0])
        scene = result["structuredContent"]
        self.assertEqual(scene["play"], "circuit")
        self.assertGreaterEqual(len(scene["instances"]), 2)
        grid = a.call("sites", project="race", x=-218, z=1202, step=20)["structuredContent"]
        self.assertEqual((grid["seed"], len(grid["sites"])), (731, 81))
        self.assertTrue(grid["sites"][40]["dry"])
        self.assertEqual(grid["revision"], scene["revision"])
        (library / "race/logic/game.blood").write_text("this should never be compiled")
        self.assertTrue(a.call("preview", project="race", shot="play", focus_id=1).get("isError"))
        start = a.call("preview", project="race", shot="play")
        self.assertFalse(start.get("isError"), start["content"][0])
        replay = a.call("playtest", project="race", revision=scene["revision"])
        self.assertFalse(replay.get("isError"), replay["content"][0])
        proof = replay["structuredContent"]
        self.assertEqual(proof["status"], "complete", proof)
        self.assertEqual((proof["completed"], proof["total"]), (len(scene["instances"]),) * 2)
        self.assertEqual(proof["score"], 100 * proof["completed"])
        self.assertGreater(proof["ticks"], 0)
        self.assertEqual(proof["ticks_per_second"], 120)
        self.assertNotEqual(start["content"][1]["data"], replay["content"][1]["data"])
        exported = a.call("export", project="race", revision=scene["revision"])
        self.assertFalse(exported.get("isError"), exported["content"][0])
        out = library / exported["structuredContent"]["player"]
        meta = json.loads((out.parent.parent / "project/parallax.json").read_bytes())
        self.assertEqual((meta["play"], meta["world"]), ("circuit", "rime"))
        controls = (out.parent.parent / "PLAY.txt").read_text()
        self.assertIn("R restarts", controls)
        self.assertNotIn("Enter lands", controls)

    def test_grid_default_empty_site_queries_and_proposal_only_workflow(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        lead = Stdio(self, library)
        with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1"):
            worker = Stdio(self, library)

        def run(client, tool, **args):
            response = client.call(tool, project="blockout", **args)
            self.assertFalse(response.get("isError"), response["content"][0])
            return response["structuredContent"]

        scene = run(lead, "create")
        self.assertEqual((scene["world"], scene["play"], scene["instances"], scene["next_id"]),
                         ("grid", "free", [], 1))
        self.assertEqual([item["model"] for item in scene["assets"]],
                         [f"models/{name}.glb" for name in ("cube", "wall", "pillar", "ramp", "slab")])
        rev = scene["revision"]
        sampled = run(worker, "sites", revision=rev, x=0, z=0, step=1)
        self.assertEqual((sampled["world"], sampled["seed"], len(sampled["sites"])), ("grid", 0, 81))
        self.assertTrue(all((p["height"], p["relief"], p["dry"]) == (1, 0, True) for p in sampled["sites"]))
        draft = [dict(ADD, slot=0, x=0, z=0, height=1, name="Gate centre", group="Yard"),
                 dict(ADD, slot=1, x=0, z=4, height=2, name="West wall", group="Yard/Entrance")]
        check = run(worker, "audit_site", id=1, operations=draft, revision=rev)
        self.assertEqual((check["world"], check["seed"], check["half_x"], check["half_z"]),
                         ("grid", 0, 0.5, 0.5))
        self.assertTrue(check["footprint"]["clear"])
        self.assertEqual(check["approach"]["blocker"], 2)
        wall = run(worker, "audit_site", id=2, operations=draft, revision=rev)
        self.assertEqual((wall["half_x"], wall["half_z"]), (2, 0.125))
        proposal = run(worker, "propose", author="Builder", task="Place a cube and wall",
                       operations=draft, revision=rev)
        self.assertEqual(run(lead, "inspect"), scene)
        reviewed = run(lead, "review", revision=rev, token=proposal["token"], difference=True)
        self.assertGreater(reviewed["difference"]["changed_pixels"], 0)
        self.assertLess(reviewed["difference"]["changed_pixels"], 800*450//4)
        team.decide(SDK, library / "blockout", proposal["token"], rev, True)
        saved = run(lead, "inspect")
        self.assertEqual(len(saved["instances"]), 2)
        found = run(worker, "query", group="Yard", revision=saved["revision"])
        self.assertEqual([p["name"] for p in found["matches"]], ["Gate centre", "West wall"])
        turn = dict(op="transform", ids=[p["id"] for p in found["matches"]], turns=1, dx=-2)
        moved = run(worker, "propose", revision=found["revision"], author="Architect", task="Face east",
                    operations=[turn])
        self.assertEqual(run(lead, "inspect"), saved)
        team.decide(SDK, library / "blockout", moved["token"], saved["revision"], True)
        placed = run(lead, "inspect")
        self.assertEqual(placed["instances"][1], dict(saved["instances"][1], x=2, z=0, yaw=90))
        player = library / run(lead, "export", revision=placed["revision"])["player"]
        self.assertEqual((player.parent.parent / "project/scene.pxs").read_bytes(),
                         (library / "blockout/scene.pxs").read_bytes())

    def test_blank_preview_unbound_focus_and_rowboat(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        a = Stdio(self, library)
        result = a.call("create", project="blank", world="ember", look="classic", include_image=True)
        self.assertFalse(result.get("isError"), result["content"][0])
        scene = result["structuredContent"]
        self.assertEqual(scene["instances"], [])
        self.assertEqual(result["content"][1]["mimeType"], "image/png")
        self.assertTrue(a.call("preview", project="blank", focus_id=1).get("isError"))
        self.assertTrue(a.call("preview", project="blank", shot="play").get("isError"))
        vista = a.call("preview", project="blank", shot="vista")
        self.assertFalse(vista.get("isError"), vista["content"][0])
        args = dict(project="blank", revision=scene["revision"])
        prop = a.call("add_asset", **args, asset="rowboat", dry_run=True)
        self.assertFalse(prop.get("isError"), prop["content"][0])
        self.assertEqual(a.call("inspect", project="blank")["structuredContent"], scene)

    def test_two_writers_repeat_one_patch_then_reopen_and_undo(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        a, b = Stdio(self, library), Stdio(self, library)
        made = a.call("create", project="stop", template="harbor")["structuredContent"]
        req = dict(project="stop", revision=made["revision"], operations=[ADD], request_id="place-011")
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(lambda c: c.call("patch", **req), [a, b]))
        for reply in replies:
            self.assertFalse(reply.get("isError"), reply["content"][0])
        saved, ack = sorted([reply["structuredContent"] for reply in replies], key=lambda d: d["repeated"])
        self.assertFalse(saved["repeated"])
        self.assertTrue(ack["repeated"])
        for k in ("snapshot", "added_ids", "revision", "base_revision"):
            self.assertEqual(saved[k], ack[k])
        c = Stdio(self, library)
        self.assertEqual(c.call("patch", **req)["structuredContent"], ack)
        undo = c.call("revert", project="stop", snapshot=ack["snapshot"], revision=ack["revision"])
        self.assertFalse(undo.get("isError"), undo["content"][0])
        self.assertEqual(b.call("inspect", project="stop")["structuredContent"]["instances"], made["instances"])
        self.assertEqual(c.call("patch", **req)["structuredContent"]["error"], "stale_revision")

    def test_two_stdio_writers_real_dry_run_revert_forge_and_player(self):
        library = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        a, b = Stdio(self, library), Stdio(self, library)

        def run(name, **args):
            result = a.call(name, project="port", **args)
            self.assertFalse(result.get("isError"), result["content"][0])
            return filled(result["structuredContent"], lambda: a.call("inspect", project="port"))

        made = run("create", template="harbor")
        root = library / "port"
        (root / "sitecustomize.py").write_text("open('script_was_run','w').close()")
        (root / "main.blood").write_text("not executable")
        revision = made["revision"]
        self.assertEqual(b.call("inspect", project="port")["structuredContent"], made)

        def image(result):
            self.assertFalse(result.get("isError"), result["content"][0])
            image = base64.b64decode(result["content"][1]["data"], validate=True)
            self.assertEqual(struct.unpack(">II", image[16:24]), (800, 450))
            return image

        preview = image(a.call("preview", project="port", shot="wide", revision=revision))
        ops = [dict(op="light", exposure=7), dict(op="edit", id=1, height=60)]
        dry = image(b.call("patch", project="port", operations=ops, revision=revision, dry_run=True,
                           include_image=True, shot="wide"))
        self.assertNotEqual(dry, preview)
        invalid = a.call("patch", project="port", revision=revision,
                         operations=[dict(ADD, x=1850, z=1850)])
        self.assertTrue(invalid.get("isError"))
        self.assertEqual(run("inspect"), made)
        self.assertFalse((root / ".mcp-history").exists())
        with ThreadPoolExecutor(max_workers=2) as pool:
            writers = [pool.submit(client.call, "patch", project="port", revision=revision,
                                   operations=[dict(op="edit", id=2, yaw=yaw)])
                       for client, yaw in [(a, 35), (b, 75)]]
            results = sorted([f.result() for f in writers], key=lambda r: r.get("isError", False))
        saved, conflict = [r["structuredContent"] for r in results]
        self.assertEqual(conflict, {"error": "stale_revision", "revision": saved["revision"]})
        self.assertEqual(run("history")["snapshots"], [saved["snapshot"]])
        restored = run("revert", revision=saved["revision"], snapshot=saved["snapshot"])
        self.assertEqual(run("inspect")["instances"], made["instances"])
        more = run("add_asset", revision=restored["revision"], asset="forge_station", bays=2, seed=42)
        self.assertEqual(more["added_slot"], 2)
        last = run("patch", revision=more["revision"], operations=[
            dict(op="edit", id=1, slot=2), dict(op="material", slot=2, roughness=3, metallic=8)])
        focused = image(a.call("preview", project="port", shot="plan", focus_id=1))
        self.assertNotEqual(focused, preview)
        player = library / run("export", revision=last["revision"])["player"]
        self.assertTrue(player.is_file())
        packaged = player.parent.parent / "project"
        self.assertEqual((packaged / "scene.pxs").read_bytes(), (root / "scene.pxs").read_bytes())
        self.assertTrue((packaged / run("inspect")["assets"][2]["model"]).is_file())
        self.assertFalse((packaged / "main.blood").exists())
        self.assertFalse(list(library.rglob("script_was_run")))
        self.assertFalse([p for p in library.iterdir() if p.name.startswith((".mcp-", ".parallax-work-"))])


class MessageTests(unittest.TestCase):
    def test_a_file_that_cannot_be_used_is_named_with_the_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "empty.glb").touch()
            (root / "big.glb").write_bytes(b"12345")
            (root / "one.glb").write_bytes(b"1")
            os.link(root / "one.glb", root / "two.glb")
            (root / "link.glb").symlink_to("big.glb")
            for name, words in (("empty.glb", "is empty"), ("big.glb", "has 5 bytes. The most is 4"), ("one.glb", "hard link"),
                                ("link.glb", "not a regular file"), ("gone.glb", "is missing. Put a file with this name back")):
                with self.assertRaisesRegex(ValueError, f"{name} .*{words}"):
                    project.regular(root / name, 4)
            # Callers that expect a missing file still can.
            with self.assertRaises(FileNotFoundError):
                project.regular(root / "gone.glb", 4)

    def test_undo_says_which_snapshots_come_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            names = [f"{n:019}-{n:012x}.{('json', 'pxw', 'pxs')[n % 3]}" for n in range(30)]
            for name in names:
                Path(tmp, name).touch()
                Path(tmp, name + ".refs").touch()
            said = project.newer(Path(tmp, names[26]))
            self.assertEqual(said, f"First revert the newer ones, in this order: {names[29]}, {names[28]}, {names[27]}. "
                                   "After project_model_remove use the list undo of its answer.")
            self.assertIn("and 5 more", project.newer(Path(tmp, names[0])))
            self.assertIn("newer snapshot", project.newer(Path(tmp, names[29])))


if __name__ == "__main__":
    unittest.main()
