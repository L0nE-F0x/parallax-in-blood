"""Integration tests for the Parallax SDK manager (tools/px.py)."""

import json
import math
import struct
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import px
import px_release as release

ROOT = Path(__file__).resolve().parents[1]
PX = ROOT / "tools" / "px.py"
BLOOD = px.find_blood()
ARCHIVE = os.environ.get("PX_BLOOD_ARCHIVE")
if not ARCHIVE and release.host() in release.COMPILERS[px.PINNED_BLOOD]:
    ARCHIVE = ROOT.parent / ".blood-tools" / release.compiler_metadata(px.PINNED_BLOOD)["filename"]


def make_sdk(target, version="0.2.0", blood="0.0.27"):
    """Synthetic pin changes for offline transactions, independent of a shared bin/kit."""
    px.copy_sdk_packages(ROOT, target)
    for name in ("models/lighthouse.glb", "models/lookout.glb", "layouts/harbor.pxs",
                 "tools/px.py", "tools/px_release.py", "tools/grid_primitives.py"):
        (target / name).parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / name, target / name)
    for name, current, new in (("workspace.blood", "0.0.26", blood), ("package.blood", "0.1.0", version)):
        (target / name).write_text((ROOT / name).read_text().replace(current, new))


def make_kit(path, version="0.1.0", blood="0.0.26"):
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "sdk"
        make_sdk(target, version, blood)
        with tarfile.open(path, "w:gz") as tar:
            tar.add(target, "parallax")


def files(directory):
    return {str(p.relative_to(directory)): release.sha256_file(p)
            for p in directory.rglob("*") if p.is_file() and ".px-history" not in p.parts}



def run_px(*args, check=True):
    env = dict(os.environ)
    env.pop("PARALLAX_UPDATE_KEY", None)
    return subprocess.run(
        [sys.executable, "-I", "-B", str(PX), *args],
        capture_output=True,
        text=True,
        check=check,
        env=env,
    )


class TestPxCli(unittest.TestCase):
    def test_doctor_json(self):
        proc = run_px("doctor", "--json")
        data = json.loads(proc.stdout)
        self.assertEqual(data["engine_version"], "0.1.0")
        self.assertEqual(data["pinned_blood"], "0.0.26")
        self.assertEqual(data["min_opengl"], "4.1")
        self.assertEqual(data["blood_version"], "0.0.26")
        self.assertTrue(data["blood_ok"])
        self.assertEqual(sorted(data["sdk_packages"]), ["assets", "engine", "surface", "swarm"])

    def test_copy_project_takes_what_is_saved_and_never_writes_over_something(self):
        with tempfile.TemporaryDirectory(prefix="px_copy_") as tmp:
            first, second = Path(tmp) / "first", Path(tmp) / "second"
            run_px("new", str(first), "--template", "blank")
            (first / "builds").mkdir()
            (first / ".mcp-history").mkdir()
            (first / "models/builds").mkdir()  # only the folder of exports at the top stays behind
            run_px("copy-project", str(first), str(second))
            self.assertEqual({p.name for p in first.iterdir()} - {p.name for p in second.iterdir()}, {"builds", ".mcp-history"})
            self.assertTrue((second / "models/builds").is_dir())
            self.assertEqual((second / "scene.pxs").read_bytes(), (first / "scene.pxs").read_bytes())
            for source, target in ((first, second), (first, first / "inside"), (first, Path(tmp) / "1st"), (Path(tmp), Path(tmp) / "third")):
                with self.assertRaises(subprocess.CalledProcessError):
                    run_px("copy-project", str(source), str(target))
            self.assertEqual({p.name for p in Path(tmp).iterdir()}, {"first", "second"})

    def test_scaffold_and_build_external_game(self):
        with tempfile.TemporaryDirectory(prefix="px_game_") as tmp:
            proj = Path(tmp) / "star_beacon"
            cache = Path(tmp) / "blood-cache"
            cache.mkdir()
            run_px("new", str(proj), "--name", "star_beacon")

            manifest = json.loads((proj / "parallax.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["project"], "star_beacon")
            self.assertEqual(manifest["world"], "grid")
            self.assertEqual((proj / manifest["scene"]).read_bytes(), b"PARALLAX 4\n0 6 0 1" + b" -1"*16 + b"\n")
            self.assertEqual(manifest["engine_version"], "0.1.0")
            self.assertEqual(manifest["blood_toolchain"], "0.0.26")
            for pkg in ("engine", "surface", "assets", "swarm"):
                self.assertTrue((proj / "sdk" / pkg / "package.blood").is_file())

            env = os.environ.copy()
            env["BLOOD_TOOLCHAIN"] = "local"
            env["BLOOD_OFFLINE"] = "1"
            env["BLOOD_NO_VERDICT_CACHE"] = "1"
            env["BLOOD_CACHE_DIR"] = str(cache)

            for cmd in (
                [str(BLOOD), "check"],
                [str(BLOOD), "lint"],
                [str(BLOOD), "test"],
            ):
                res = subprocess.run(cmd, cwd=proj, env=env, capture_output=True, text=True, check=False)
                self.assertEqual(res.returncode, 0, f"{cmd} failed:\n{res.stdout}\n{res.stderr}")

            bin_path = Path(tmp) / "star_beacon_bin"
            build = subprocess.run(
                [str(BLOOD), "build", "--release", "star_beacon.main", "-o", str(bin_path)],
                cwd=proj,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(build.returncode, 0, f"build failed:\n{build.stdout}\n{build.stderr}")
            run_out = subprocess.run([str(bin_path)], capture_output=True, text=True, check=False)
            self.assertEqual(run_out.returncode, 0, f"run failed:\n{run_out.stdout}\n{run_out.stderr}")
            self.assertIn("Parallax SDK project star_beacon | ticks 6 | visible 1 | grid_y 1 m", run_out.stdout)

    def test_grid_assets_are_solid_metre_meshes_and_portable(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, second = Path(tmp) / "blockout", Path(tmp) / "second"
            run_px("new", first)
            run_px("new", second, "--template", "blank", "--world", "grid")
            self.assertEqual(files(first / "models"), files(second / "models"))
            doc = json.loads((first / "parallax.json").read_bytes())
            self.assertEqual(len(list((first / "models").iterdir())), 5)
            expected = [("cube", 1, 1, 1), ("wall", 4, 2, 0.25), ("pillar", 1, 3, 1),
                        ("ramp", 2, 1, 3), ("slab", 4, 1, 4)]
            for slot, (name, width, height, depth) in zip(("model", "second", "asset2", "asset3", "asset4"), expected):
                self.assertEqual(doc[slot], f"models/{name}.glb")
                raw = (first / doc[slot]).read_bytes()
                self.assertEqual(struct.unpack_from("<4sII", raw), (b"glTF", 2, len(raw)))
                length, tag = struct.unpack_from("<I4s", raw, 12)
                self.assertEqual((length % 4, tag), (0, b"JSON"))
                gltf = json.loads(raw[20:20+length])
                data = raw[28+length:]
                self.assertEqual(struct.unpack_from("<I4s", raw, 20+length), (len(data), b"BIN\0"))
                offsets = [b.get("byteOffset", 0) for b in gltf["bufferViews"]]
                positions = list(struct.iter_unpack("<3f", data[:offsets[1]]))
                normals = list(struct.iter_unpack("<3f", data[offsets[1]:offsets[2]]))
                indices = struct.unpack_from(f'<{gltf["accessors"][2]["count"]}H', data, offsets[2])
                self.assertEqual(len(positions), len(normals))
                self.assertEqual(list(map(min, zip(*positions))), [-width/2, 0, -depth/2])
                self.assertEqual(list(map(max, zip(*positions))), [width/2, height, depth/2])
                if name == "ramp":
                    self.assertTrue(all(z > 0 for x, y, z in positions if y > 0))
                # Check winding, normals and one reverse edge per directed
                # edge after welding duplicated face vertices by position.
                edges = set()
                for i in range(0, len(indices), 3):
                    a, b, c = (positions[k] for k in indices[i:i+3])
                    x, y, z = (b[k]-a[k] for k in range(3))
                    u, v, w = (c[k]-a[k] for k in range(3))
                    n = (y*w - z*v, z*u - x*w, x*v - y*u)
                    self.assertGreater(sum(k*(p-q) for k,p,q in zip(n, a, (0, height/4, 0))), 0)
                    for ident in indices[i:i+3]:
                        self.assertAlmostEqual(math.hypot(*normals[ident]), 1.0, places=6)
                        self.assertAlmostEqual(sum(k*v for k,v in zip(n, normals[ident])), math.hypot(*n), places=6)
                    for edge in [(a,b), (b,c), (c,a)]:
                        self.assertNotIn(edge, edges)
                        edges.add(edge)
                self.assertEqual(edges, {(b,a) for a,b in edges})

    def test_grid_rejects_game_templates_and_keeps_explicit_blank_islands(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "invalid"
            for template in ("harbor", "circuit", "salvage", "tempest"):
                result = run_px("new", target, "--template", template, "--world", "grid", check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(target.exists())
            for island, light in [("aster", "0 3 8"), ("rime", "0 2 3"), ("ember", "0 5 4")]:
                room = Path(tmp) / island
                run_px("new", room, "--template", "blank", "--world", island)
                manifest = json.loads((room / "parallax.json").read_bytes())
                self.assertEqual(manifest["world"], island)
                self.assertEqual((room / "scene.pxs").read_text(), f"PARALLAX 1\n{light}\n")
                for field in ("model", "second"):
                    self.assertEqual((room / manifest[field]).read_bytes(), (ROOT / manifest[field]).read_bytes())

    def test_release_manifest_slot_update_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory(prefix="px_hub_") as tmp:
            tmp_path = Path(tmp)
            hub = tmp_path / "hub"
            feed_dir = tmp_path / "feed"
            feed_dir.mkdir()
            kit_v1 = feed_dir / "parallax-0.1.0.tar.gz"
            kit_v2 = feed_dir / "parallax-0.2.0.tar.gz"
            make_kit(kit_v1)
            make_kit(kit_v2, "0.2.0", "0.0.27")

            m1 = feed_dir / "release-0.1.0.json"
            m2 = feed_dir / "release-0.2.0.json"
            run_px(
                "release-manifest",
                "--kit", str(kit_v1),
                "--out", str(m1),
                "--version", "0.1.0",
                "--blood-version", "0.0.26",
            )
            run_px(
                "release-manifest",
                "--kit", str(kit_v2),
                "--out", str(m2),
                "--version", "0.2.0",
                "--blood-version", "0.0.27",
            )

            # Install 0.1.0 via update --apply
            run_px("update", "--feed", str(m1), "--home", str(hub), "--apply")
            state1 = json.loads((hub / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state1["active"], "0.1.0")
            self.assertTrue((hub / "engines" / "0.1.0" / "workspace.blood").is_file())

            # Check-only against 0.2.0 reports update available without mutating state
            chk = run_px("update", "--feed", str(m2), "--home", str(hub))
            self.assertIn("Update available", chk.stdout)
            state_chk = json.loads((hub / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state_chk["active"], "0.1.0")

            # Tampered SHA-256 must fail atomically with zero staging leftovers
            bad_m = feed_dir / "release-bad.json"
            bad_obj = json.loads(m2.read_text(encoding="utf-8"))
            bad_obj["engine_version"] = "0.2.1"
            bad_obj["kit_sha256"] = "0" * 64
            bad_m.write_text(json.dumps(bad_obj), encoding="utf-8")
            fail = run_px("update", "--feed", str(bad_m), "--home", str(hub), "--apply", check=False)
            self.assertNotEqual(fail.returncode, 0)
            self.assertIn("SHA-256 mismatch", fail.stderr)
            self.assertFalse((hub / "engines" / "0.2.1").exists())
            leftovers = [p.name for p in (hub / "engines").iterdir() if p.name.startswith(".staging-")]
            self.assertEqual(leftovers, [])
            self.assertEqual(json.loads((hub / "state.json").read_text(encoding="utf-8"))["active"], "0.1.0")

            wrong = json.loads(m2.read_text())
            wrong["blood_toolchain"] = json.loads(m1.read_text())["blood_toolchain"]
            bad_m.write_text(json.dumps(wrong))
            fail = run_px("update", "--feed", str(bad_m), "--home", str(hub), "--apply", check=False)
            self.assertNotEqual(fail.returncode, 0)
            self.assertIn("pins do not match", fail.stderr)
            self.assertFalse((hub / "engines" / "0.2.0").exists())

            # Valid update to 0.2.0 installs side by side and preserves 0.1.0
            run_px("update", "--feed", str(m2), "--home", str(hub), "--apply")
            state2 = json.loads((hub / "state.json").read_text(encoding="utf-8"))
            self.assertEqual(state2["active"], "0.2.0")
            self.assertIn("0.1.0", state2["slots"])
            self.assertIn("0.2.0", state2["slots"])
            self.assertEqual(state2["slots"]["0.1.0"]["blood_toolchain"], "0.0.26")
            self.assertEqual(state2["slots"]["0.2.0"]["blood_toolchain"], "0.0.27")
            self.assertTrue((hub / "engines" / "0.1.0" / "workspace.blood").is_file())
            self.assertTrue((hub / "engines" / "0.2.0" / "workspace.blood").is_file())

    def test_upgrade_project_preserves_backups_and_updates_pin(self):
        with tempfile.TemporaryDirectory(prefix="px_upg_") as tmp:
            proj = Path(tmp) / "beacon_game"
            run_px("new", str(proj), "--name", "beacon_game")
            target = Path(tmp) / "new_sdk"
            make_sdk(target)
            (proj / "sdk" / "previous_only").write_text("preserve me")
            before = files(proj)
            result = run_px(
                "upgrade-project",
                str(proj),
                "--sdk", str(target),
                "--version", "0.2.0",
                "--blood-version", "0.0.27",
            )
            self.assertTrue((proj / "parallax.json.bak").is_file())
            self.assertTrue((proj / "workspace.blood.bak").is_file())
            new_manifest = json.loads((proj / "parallax.json").read_text(encoding="utf-8"))
            self.assertEqual(new_manifest["engine_version"], "0.2.0")
            self.assertEqual(new_manifest["blood_toolchain"], "0.0.27")
            ws_text = (proj / "workspace.blood").read_text(encoding="utf-8")
            self.assertIn('toolchain: "0.0.27"', ws_text)
            old_ws = (proj / "workspace.blood.bak").read_text(encoding="utf-8")
            self.assertIn('toolchain: "0.0.26"', old_ws)
            self.assertFalse((proj / "sdk" / "previous_only").exists())
            self.assertEqual(new_manifest["scene"], "scene.pxs")
            snapshot = result.stdout.split()[-1]
            run_px("rollback-project", str(proj), "--snapshot", snapshot)
            restored = {k: v for k, v in files(proj).items() if not k.endswith(".bak")}
            self.assertEqual(restored, before)

    def test_harbor_template_and_invalid_inputs_leave_target_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "harbor"
            run_px("new", target, "--template", "harbor")
            self.assertEqual((target / "scene.pxs").read_bytes(), (ROOT / "layouts/harbor.pxs").read_bytes())
            before = files(target)
            self.assertNotEqual(run_px("new", target, check=False).returncode, 0)
            self.assertNotEqual(run_px("upgrade-project", target, "--version", "7.8.9", check=False).returncode, 0)
            self.assertEqual(files(target), before)
            (target / "workspace.blood").write_text("Workspace {}")
            before = files(target)
            self.assertNotEqual(run_px("upgrade-project", target, check=False).returncode, 0)
            self.assertEqual(files(target), before)
            broken = Path(tmp) / "broken"
            make_sdk(broken)
            (broken / "models" / "lookout.glb").unlink()
            new = Path(tmp) / "new"
            self.assertNotEqual(run_px("new", new, "--world", "aster", "--sdk", broken, check=False).returncode, 0)
            self.assertFalse(new.exists())

    def test_upgrade_failed_rename_restores_project_and_previous_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            run_px("new", project)
            (project / "sdk" / "custom").write_text("previous SDK")
            (project / "workspace.blood.bak").write_text("existing backup")
            before = files(project)
            replace = os.replace

            def fail_on_last_file(src, dst):
                if Path(src) == project / ".px-upgrade" / "new" / "workspace.blood.bak":
                    raise OSError("simulated final rename failure")
                replace(src, dst)

            with patch.object(os, "replace", side_effect=fail_on_last_file):
                self.assertEqual(px.main(["upgrade-project", str(project)]), 1)
            self.assertEqual(files(project), before)
            self.assertFalse((project / ".px-upgrade").exists())

    def test_interrupted_upgrade_can_be_recovered(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            run_px("new", project)
            (project / "sdk" / "custom").write_text("previous SDK")
            before = files(project)
            code = """
import os, px, sys
from pathlib import Path
replace = os.replace
def interrupted(src, dst):
    replace(src, dst)
    if Path(dst) == Path(sys.argv[1]) / "parallax.json":
        os._exit(51)
os.replace = interrupted
sys.exit(px.main(["upgrade-project", sys.argv[1]]))
"""
            proc = subprocess.run([sys.executable, "-B", "-c", code, project], cwd=ROOT / "tools")
            self.assertEqual(proc.returncode, 51)
            self.assertTrue((project / ".px-upgrade" / "journal.json").exists())
            self.assertNotEqual(run_px("upgrade-project", project, check=False).returncode, 0)
            run_px("recover-project", project)
            self.assertEqual(files(project), before)
            self.assertFalse((project / ".px-upgrade").exists())

    def test_recovery_rejects_unrecognized_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "project"
            run_px("new", project)
            tx = project / ".px-upgrade"
            tx.mkdir()
            (tx / "keep.me").write_text("unrelated data")
            before = files(project)
            self.assertNotEqual(run_px("recover-project", project, check=False).returncode, 0)
            self.assertEqual(files(project), before)

    def test_host_binaries_reject_foreign_architecture_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in release.HOST_BINARIES:
                (root / name).write_bytes(b"wrong architecture")
            with self.assertRaisesRegex(ValueError, "binary"):
                release.copy_host(root, root / "bad")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                release.copy_host(root, root / "changed", {n: "0" * 64 for n in release.HOST_BINARIES})

    def test_survey_bundle_is_explicit_and_bound_by_hash(self):
        source = ROOT / "bin"
        if not all((source / name).is_file() for name in release.AGENT_BINARIES):
            self.skipTest("needs all three native tools")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = release.copy_host(source, root / "old")
            self.assertEqual(set(legacy), set(release.HOST_BINARIES))
            self.assertEqual(legacy, release.copy_host(root / "old", root / "legacy-slot", legacy))
            full = release.copy_host(source, root / "full", with_survey=True)
            self.assertEqual(set(full), set(release.AGENT_BINARIES))
            import pack_studio
            self.assertEqual({n.removesuffix(".exe") for n in release.STUDIO_BINARIES}, set(pack_studio.PROGRAMS))
            with self.assertRaisesRegex(ValueError, "Invalid host"):
                release.copy_host(source, root / "extra", {**full, "unrelated": "0" * 64})
            (root / "full" / release.SURVEY_BINARY).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                release.copy_host(root / "full", root / "changed", full)

    def test_slot_failure_and_malformed_archives_never_activate(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp) / "hub"
            kit = Path(tmp) / "src.tar.gz"
            make_kit(kit)
            with patch.object(px, "atomic_write_json", side_effect=OSError("simulated hub state error")):
                with self.assertRaises(OSError):
                    px.install_slot_impl(kit, release.sha256_file(kit), "0.1.0", "0.0.26", hub)
            self.assertFalse((hub / "state.json").exists())
            self.assertEqual(list((hub / "engines").iterdir()), [])
            for name in ("../outside", "parallax/../../outside", "bad\\path", "/absolute", "link"):
                with tarfile.open(kit, "w:gz") as tar:
                    entry = tarfile.TarInfo(name)
                    if name == "link":
                        entry.type = tarfile.SYMTYPE
                        entry.linkname = "untrusted"
                    tar.addfile(entry)
                with self.assertRaises(ValueError):
                    px.install_slot_impl(kit, release.sha256_file(kit), "0.1.0", "0.0.26", hub)
            self.assertEqual(list((hub / "engines").iterdir()), [])

    def test_interrupted_slot_install_retries_only_with_matching_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            hub = Path(tmp) / "hub"
            kit = Path(tmp) / "src.tar.gz"
            make_kit(kit)
            code = """
import os, px, sys
px.atomic_write_json = lambda *_: os._exit(51)
px.install_slot_impl(sys.argv[1], px.sha256_file(sys.argv[1]), "0.1.0", "0.0.26", sys.argv[2])
"""
            proc = subprocess.run([sys.executable, "-B", "-c", code, kit, hub], cwd=ROOT / "tools")
            self.assertEqual(proc.returncode, 51)
            self.assertFalse((hub / "state.json").exists())
            self.assertEqual([p.name for d in (hub / "engines").glob(".staging-*")
                              for p in d.rglob("*") if p.is_file()], [])
            self.assertTrue(kit.is_file())
            installed = hub / "engines" / "0.1.0" / "tools" / "px.py"
            original = installed.read_bytes()
            installed.write_bytes(b"local changes")
            args = (kit, release.sha256_file(kit), "0.1.0", "0.0.26", hub)
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                px.install_slot_impl(*args)
            self.assertEqual(installed.read_bytes(), b"local changes")
            self.assertFalse((hub / "state.json").exists())
            installed.write_bytes(original)
            px.install_slot_impl(*args)
            self.assertEqual(json.loads((hub / "state.json").read_bytes())["active"], "0.1.0")

    @unittest.skipUnless(ARCHIVE and Path(ARCHIVE).is_file() and shutil.which("openssl"),
                         "needs OpenSSL and the pinned local Blood archive (PX_BLOOD_ARCHIVE)")
    def test_signed_bundle_reproducible_pinned_compiler_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kit, key, pub = root / "source.tar.gz", root / "test.pem", root / "public.pem"
            make_kit(kit)
            subprocess.run(["openssl", "genpkey", "-algorithm", "Ed25519", "-out", key], check=True)
            subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", pub], check=True)
            host_args = ["--with-host"] if all((ROOT / "bin" / name).is_file() for name in release.HOST_BINARIES) else []
            if host_args and (ROOT / "bin" / release.SURVEY_BINARY).is_file():
                host_args.append("--with-survey")
            for destination in ("one", "two"):
                run_px("bundle", "--kit", kit, "--blood-archive", ARCHIVE,
                       "--out", root / destination, "--sign-key", key, *host_args)
            self.assertEqual(files(root / "one"), files(root / "two"))
            feed, hub = root / "one" / "parallax-release.json", root / "hub"
            args = ["update", "--feed", feed, "--home", hub]
            self.assertNotEqual(run_px(*args, "--apply", check=False).returncode, 0)
            args.extend(["--public-key", pub])
            valid = feed.read_bytes()
            feed.write_bytes(valid + b" ")
            fail = run_px(*args, "--apply", check=False)
            self.assertIn("signature verification failed", fail.stderr)
            self.assertFalse(hub.exists())
            feed.write_bytes(valid)
            altered = json.loads(valid)
            altered["compiler"]["platform"] = "other-arch"
            feed.write_text(json.dumps(altered))
            release.openssl_signature(feed, key, sign=True)
            self.assertIn("platform mismatch", run_px(*args, "--apply", check=False).stderr)
            self.assertFalse(hub.exists())
            feed.write_bytes(valid)
            release.openssl_signature(feed, key, sign=True)
            run_px(*args)
            self.assertFalse(hub.exists())
            meta = json.loads(valid)["compiler"]
            archive = root / "one" / meta["filename"]
            archive.write_bytes(b"tampered compiler")
            fail = run_px(*args, "--apply", check=False)
            self.assertIn("SHA-256 mismatch", fail.stderr)
            self.assertFalse((hub / "state.json").exists())
            self.assertEqual(list((hub / "engines").iterdir()), [])
            shutil.copy2(ARCHIVE, archive)
            subprocess.run([sys.executable, "-I", "-B", str(PX), "update", "--feed", feed, "--home", hub,
                            "--public-key", pub, "--apply"],
                           env=dict(os.environ, PARALLAX_UPDATE_KEY=str(pub)), check=True)
            slot = json.loads((hub / "state.json").read_bytes())["slots"]["0.1.0"]
            compiler = Path(slot["blood_path"])
            self.assertTrue(compiler.is_file())
            if host_args:
                self.assertTrue(os.access(slot["executable"], os.X_OK))
                names = release.AGENT_BINARIES if "--with-survey" in host_args else release.HOST_BINARIES
                for name in names:
                    installed = Path(slot["path"]) / "bin" / name
                    self.assertEqual(release.sha256_file(installed), release.sha256_file(ROOT / "bin" / name))
            self.assertIn("0.0.26", subprocess.check_output([compiler, "--version"], text=True))
            env = dict(os.environ, BLOOD_TOOLCHAIN="local", BLOOD_OFFLINE="1", BLOOD_NO_VERDICT_CACHE="1",
                       BLOOD_CACHE_DIR=str(root / "cache"))
            env.pop("BLOOD", None)
            tool = Path(slot["path"]) / "tools" / "px.py"
            doctor = json.loads(subprocess.check_output([sys.executable, "-B", tool, "doctor", "--json"], env=env))
            self.assertEqual(doctor["blood_path"], str(compiler))
            game = root / "beacon"
            subprocess.run([sys.executable, "-B", tool, "new", game], env=env, check=True)
            subprocess.run([compiler, "check"], cwd=game, env=env, check=True)
            self.assertIn("Up to date", run_px(*args).stdout)
            run_px(*args, "--apply")


if __name__ == "__main__":
    unittest.main()
