"""Compose, verify and corrupt a temporary browser campaign."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import web_campaign as campaign
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import web_campaign as campaign


@unittest.skipUnless(os.name == "posix", "Requires project directory locks")
class Campaign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name).resolve()
        cls.roots = [cls.base / n for n in ("Relay", "Keeper", "Vale")]
        for root in cls.roots:
            subprocess.run([sys.executable, "-IB", campaign.SDK / "tools/px.py", "new", root,
                            "--template", root.name.lower()], check=True, stdout=subprocess.PIPE)
        cls.out = cls.base / "game"
        cls.report = campaign.build(cls.roots, cls.out)
        cls.files = campaign.web_serve.snapshot(cls.out)
        cls.catalog = json.loads(cls.files[campaign.web_serve.MANIFEST])["scene"]
        cls.levels = json.loads(cls.files[cls.catalog])["levels"]

    def test_lazy_assets(self):
        self.assertEqual([l["title"] for l in self.levels], ["Pulse Relay", "Star Keeper", "Lantern Vale"])
        self.assertEqual(self.report["files"], len(self.files))
        self.assertEqual(self.report["size"], sum(map(len, self.files.values())))
        self.assertFalse(re.search(rb"<script>", self.files["index.html"]))
        self.assertNotIn(b"data:application", self.files[self.catalog])
        self.assertEqual(len([p for p in self.files if p.endswith("/vale/main.js")]), 1)
        graphs = [json.loads(self.files[level["scene"]]) for level in self.levels]
        self.assertEqual([scene["mode"] for scene in graphs], ["custom", "custom", "vale"])
        self.assertNotIn(graphs[1]["hero"], self.levels[0]["sizes"])
        self.assertEqual([sum(l["sizes"].values()) for l in self.levels],
                         [l["bytes"] for l in self.report["levels"]])
        self.assertFalse(any((root / "builds").exists() for root in self.roots))

    def test_deterministic_no_overwrite(self):
        result = campaign.build(self.roots, self.base / "copy")
        self.assertEqual(self.report["manifest_sha256"], result["manifest_sha256"])
        with self.assertRaisesRegex(ValueError, "unused"):
            campaign.build(self.roots, self.out)
        self.assertEqual(campaign.web_serve.snapshot(self.out), self.files)

    def test_incomplete_inventory(self):
        files = dict(self.files)
        doc = json.loads(files[self.catalog])
        child = doc["levels"][1]
        scene = json.loads(files[child["scene"]])
        del files[scene["hero"]]
        with self.assertRaisesRegex(ValueError, "glb"):
            campaign.web_serve.check_scene(files, self.catalog)
        files = dict(self.files)
        child["sizes"][scene["hero"]] += 1
        files[self.catalog] = json.dumps(doc).encode()
        with self.assertRaisesRegex(ValueError, "inventory"):
            campaign.web_serve.check_scene(files, self.catalog)
        child["scene"] = self.catalog
        files[self.catalog] = json.dumps(doc).encode()
        with self.assertRaisesRegex(ValueError, "nested"):
            campaign.web_serve.check_scene(files, self.catalog)

    def test_bad_levels_leave_no_output(self):
        output = self.base / "reject"
        for paths in ([], self.roots[:1], self.roots * 5, self.roots[:1] * 2):
            with self.assertRaises(ValueError):
                campaign.build(paths, output)
        with self.assertRaisesRegex(ValueError, "outside"):
            campaign.build(self.roots, self.roots[0] / "published")
        with patch.object(campaign.web_serve, "BUDGET", 10):
            with self.assertRaisesRegex(ValueError, "exceeds"):
                campaign.build(self.roots, output)
        self.assertFalse(output.exists())

    def test_stale_level_blocks_publication(self):
        original = campaign.web_export.local
        output = self.base / "stale"

        def stale(*args, **kwargs):
            result = original(*args, **kwargs)
            result["revision"] = "a" * 64
            return result

        with patch.object(campaign.web_export, "local", stale):
            with self.assertRaisesRegex(ValueError, "evision"):
                campaign.build(self.roots[:2], output)
        self.assertFalse(output.exists())
        self.assertFalse(list(self.base.glob(".px-campaign-*")))


if __name__ == "__main__":
    unittest.main()
