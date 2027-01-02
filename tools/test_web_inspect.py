"""Offline bridge checks. Set PARALLAX_MCP_BROWSER_TEST=1 to include real sandboxed Chrome."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import test_web_export as fixtures, web_inspect
    from .test_project_mcp import Stdio, bridge, request, tool
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_web_export as fixtures
    import web_inspect
    from test_project_mcp import Stdio, bridge, request, tool


@unittest.skipUnless(os.name == "posix", "Requires POSIX directory locking")
class BrowserPreview(unittest.TestCase):
    call = fixtures.BrowserExport.call

    def setUp(self):
        self.enterContext(patch.dict(os.environ, PARALLAX_WEB_PREVIEW="1"))
        fixtures.BrowserExport.setUp(self)

    def test_a_package_brings_its_own_playwright(self):
        with tempfile.TemporaryDirectory() as tmp:
            kit = Path(tmp) / "browser-preview/node_modules/playwright"
            kit.mkdir(parents=True)
            (kit / "index.mjs").write_text("")
            clean = {k: v for k, v in os.environ.items() if k != "PARALLAX_PLAYWRIGHT"}
            with patch.dict(os.environ, {**clean, "PARALLAX_CHROME": sys.executable}, clear=True), \
                    patch.object(web_inspect, "__file__", str(Path(tmp) / "parallax/tools/web_inspect.py")), \
                    patch.object(web_inspect.shutil, "which", lambda name: sys.executable if name == "node" else None):
                self.assertEqual(web_inspect.dependencies()[2], (kit / "index.mjs").resolve())
                (kit / "index.mjs").unlink()
                with self.assertRaises(ValueError):
                    web_inspect.dependencies()

    def test_opt_in_and_proposal_permissions(self):
        for value in ("", "0", "true"):
            with patch.dict(os.environ, PARALLAX_WEB_PREVIEW=value):
                disabled = bridge.Server()
                disabled.handle(request("initialize"))
                self.assertNotIn("project_web_preview", disabled.tools)
                self.assertEqual(disabled.handle(tool("web_preview"))["error"]["code"], -32602)
        with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1", PARALLAX_REVIEW_LEAD="1"):
            client = Stdio(self, self.library)
        listing = client.send(request("tools/list"))["result"]["tools"]
        tools = {t["name"]: t["annotations"] for t in listing}
        self.assertEqual({n for n, info in tools.items() if not info["readOnlyHint"]}, {"project_propose"})
        self.assertTrue(tools["project_web_preview"]["readOnlyHint"])
        self.assertNotIn("project_web", tools)
        self.assertNotIn("project_export", tools)

    def test_reject_unbounded_input_or_host_commands(self):
        cases = [
            {"steps": []}, {"steps": [dict(frames=1)] * 33}, {"steps": [dict(frames=181)] * 2},
            {"steps": [dict(frames=True)]}, {"steps": [dict(frames=0)]},
        ]
        cases.extend(dict(steps=[dict(frames=1, keys=keys)]) for keys in (
            [], ["Escape"] * 2, ["Enter", "Escape", "Space", "ArrowLeft", "F3"],
            ["Alt+F4"], ["javascript:alert(1)"], [{}], "Enter", False))
        cases.extend([dict(browser="/usr/bin/other"), dict(backend="raw"), dict(viewport="big"),
                      dict(url="file:///"), dict(web={}), dict(script="alert(1)"), dict(focus_id=0)])
        with patch.object(web_inspect, "capture") as capture:
            for args in cases:
                with self.subTest(args=args):
                    self.call("web_preview", error=True, **args)
            response = self.server.handle(tool("web_preview", project="test"))
            self.assertTrue(response["result"]["isError"])
            self.call("web_preview", error=True, revision="0" * 64)
            capture.assert_not_called()

    def test_private_operations_and_revision_race(self):
        original = self.scene.read_bytes()

        def probe(sdk, build, args):
            data = fixtures.payload((build / "index.html").read_bytes())
            self.assertEqual(data["instances"][0]["x"], 9)
            self.assertEqual(original, self.scene.read_bytes())
            self.assertFalse((self.root / "builds").exists())
            return dict(mode="gallery"), b"image"

        ops = [dict(op="edit", id=1, x=9)]
        with patch.object(web_inspect, "capture", side_effect=probe):
            result = self.call("web_preview", operations=ops)
            self.assertTrue(result["proposed"])
            self.assertEqual(result["preview"]["mode"], "gallery")
        self.assertEqual(self.call("inspect")["revision"], self.rev)

        def race(sdk, build, args):
            self.scene.write_bytes(original.replace(b"Track/Loop", b"Track/Split"))
            return {}, b"stale"

        with patch.object(web_inspect, "capture", side_effect=race):
            result = self.call("web_preview", error=True)
        self.assertEqual(result["structuredContent"]["error"], "stale_revision")
        self.assertEqual([c["type"] for c in result["content"]], ["text"])
        self.assertFalse([p for p in self.library.iterdir() if p.name.startswith((".mcp-", ".parallax-work-"))])
        self.assertFalse((self.root / ".mcp-history").exists())

    def test_private_profile_and_launcher_failure(self):
        with patch.dict(os.environ, PARALLAX_CHROME="relative"):
            with self.assertRaisesRegex(ValueError, "absolute"):
                web_inspect.dependencies()
        with patch.dict(os.environ, PARALLAX_PLAYWRIGHT="relative", PARALLAX_CHROME=sys.executable):
            with self.assertRaisesRegex(ValueError, "Playwright"):
                web_inspect.dependencies()

        def timeout(cmd, *, env, cwd, **kwargs):
            self.assertEqual(env["HOME"], cwd)
            self.assertNotIn("NODE_OPTIONS", env)
            self.assertNotIn("PARALLAX_PROJECTS", env)
            self.assertNotIn("HTTP_PROXY", env)
            self.assertEqual(kwargs["timeout"], 45)
            raise subprocess.TimeoutExpired(cmd, 45)

        with patch.dict(os.environ, NODE_OPTIONS="ignored", HTTP_PROXY="ignored"), \
                patch.object(web_inspect, "dependencies", return_value=("node", "/bin/browser", "/module")), \
                patch.object(subprocess, "run", side_effect=timeout):
            with self.assertRaisesRegex(ValueError, "45 seconds"):
                web_inspect.capture(fixtures.SDK, self.root, {})
        self.assertFalse(list(self.library.glob(".view-*")))

    def test_a_crashed_worker_does_not_send_private_paths(self):
        with patch.object(web_inspect, "dependencies", return_value=("node", "/bin/browser", "/module")), \
                patch.object(subprocess, "run") as run:
            for response in (b"", b"[]", b"worker crashed", b'{"error":42}', b"x" * 2049):
                run.return_value = subprocess.CompletedProcess([], 1, response, b"at file:///hidden/preview/worker:92")
                with self.assertRaisesRegex(ValueError, "preview worker stopped") as error:
                    web_inspect.capture(fixtures.SDK, self.root, {})
                self.assertNotIn("hidden", str(error.exception))
        self.assertFalse(list(self.library.glob(".view-*")))

    @unittest.skipUnless(os.getenv("PARALLAX_MCP_BROWSER_TEST") == "1", "Set PARALLAX_MCP_BROWSER_TEST=1 for Chrome")
    def test_screenshot_retry_keeps_the_same_page_and_tick(self):
        """Only retry a lost compositor read. Never seek twice or retry unrelated errors."""
        _, _, playwright = web_inspect.dependencies()
        bridge = self.tmp / "playwright"
        bridge.mkdir()
        folder = self.library / "temporary-build"
        folder.mkdir()
        (folder / "index.html").write_text("""<!doctype html><body data-mode="play">
            <canvas id="view" data-backend="webgl2"></canvas><script>
            let count=0;
            window.parallaxPlay={seek:async tick=>({tick,at:tick,sequence:++count})};
            </script>""")
        # Wrap real Playwright in the test directory. Count reads across browser restarts too.
        module = """import {chromium as real} from MODULE;
        import {appendFileSync} from 'node:fs';
        export const chromium={async launch(options){
          const browser=await real.launch(options),create=browser.newContext.bind(browser);
          browser.newContext=async options=>{
            const context=await create(options),open=context.newPage.bind(context);
            context.newPage=async()=>{
              const page=await open(),read=page.screenshot.bind(page);
              let attempt=0;
              page.screenshot=options=>{
                appendFileSync(LOG,options.path+'\\n');
                if(++attempt<=LIMIT)throw Error(REASON);
                return read(options);
              };
              return page;
            };
            return context;
          };
          return browser;
        }};"""
        problem = "page.screenshot: Protocol error (Page.captureScreenshot): Unable to capture screenshot"
        for limit, reason, want in ((1, problem, ["0.png", "0.png", "1.png"]),
                                    (3, problem, ["0.png", "0.png"]),
                                    (2, "page.screenshot: Target closed", ["0.png"])):
            log = bridge / f"{limit}.log"
            (bridge / "index.mjs").write_text(module.replace("MODULE", json.dumps(playwright.as_uri()))
                .replace("LOG", json.dumps(str(log))).replace("LIMIT", str(limit)).replace("REASON", json.dumps(reason)))
            with patch.dict(os.environ, PARALLAX_PLAYWRIGHT=str(bridge)):
                args = (fixtures.SDK, folder, ["6", "10"], (480, 270))
                if limit == 1:
                    rows, images = web_inspect.frames(*args, backend="webgl2")
                    self.assertEqual([(r["tick"], r["sequence"]) for r in rows], [(6, 1), (10, 2)])
                    self.assertEqual(len(images), 2)
                else:
                    with self.assertRaises(ValueError) as error:
                        web_inspect.frames(*args, backend="webgl2")
                    self.assertIn(reason, str(error.exception))
            self.assertEqual(log.read_text().splitlines(), want)
            self.assertFalse(list(self.library.glob(".view-*")))

    @unittest.skipUnless(sys.platform.startswith("linux") and os.getenv("PARALLAX_MCP_BROWSER_TEST") == "1",
                         "Set PARALLAX_MCP_BROWSER_TEST=1 for Linux Chrome")
    def test_graphics_startup_can_retry_without_masking_a_game_failure(self):
        """Simulate the two startup reports, even on a machine with a working canvas."""
        page = """<!doctype html><body data-mode="error"><canvas id="view"></canvas>
        <div id="load">Game step failed at the WebGL 2 gate.</div><script>
        const q=new URLSearchParams(location.search),gpu=q.get('backend')==='webgpu';
        const copy=q.get('present')==='readback',view=document.querySelector('canvas').dataset;
        if(gpu&&(!copy||FAIL_COPY)){
          view.unavailable=copy?'device':'FIRST';
        }else{
          document.body.dataset.mode='play';
          view.backend=gpu?'webgpu':'webgl2';view.presentation=copy?'readback':'direct';
          if(gpu)view.adapter=JSON.stringify({vendor:'test',architecture:'test',fallback:true});
          window.parallaxPlay={seek:async tick=>({tick,at:tick}),verifyResume:at=>({tick:at})};
        }
        </script>"""
        folder = self.library / "temporary-build"
        folder.mkdir()

        def capture(reason, *, fail_copy=False):
            (folder / "index.html").write_text(page.replace("FIRST", reason).replace("FAIL_COPY", str(fail_copy).lower()))
            result, images = web_inspect.frames(fixtures.SDK, folder, ["6", "10"], (480, 270),
                                                backend="webgpu", resume_at=7)
            self.assertEqual(result["resume"], {"tick": 7})
            self.assertEqual(len(images), 2)
            self.assertEqual([row["tick"] for row in result["rows"]], [6, 10])
            a, b = [row["renderer"] for row in result["rows"]]
            self.assertEqual(a, b)
            return a

        with patch.dict(os.environ, PARALLAX_PREVIEW_VULKAN="1"):
            copied = capture("surface")
            self.assertEqual((copied["backend"], copied["presentation"]), ("webgpu", "readback"))
            self.assertTrue(copied["adapter"]["fallback"])
            self.assertIn("copy", copied["retry"])
            for mode in (capture("device"), capture("surface", fail_copy=True)):
                self.assertEqual((mode["backend"], mode["presentation"]), ("webgl2", "direct"))
                self.assertIn("separately", mode["fallback"])
            with self.assertRaisesRegex(ValueError, "Game step failed"):
                capture("unrelated")
        with patch.dict(os.environ, PARALLAX_PREVIEW_VULKAN="0"):
            with self.assertRaisesRegex(ValueError, "Game step failed"):
                capture("surface")
        self.assertFalse(list(self.library.glob(".view-*")))

    @unittest.skipUnless(os.getenv("PARALLAX_MCP_BROWSER_TEST") == "1", "Set PARALLAX_MCP_BROWSER_TEST=1 for Chrome")
    def test_chrome_draws_without_a_display(self):
        """Most coding agents pass on only HOME, PATH and a few others. Chrome alone finds no WebGL 2 then."""
        self.rev = self.call("web", web=fixtures.RUNNER)["revision"]
        with patch.dict(os.environ):
            for name in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "XDG_SESSION_TYPE"):
                os.environ.pop(name, None)
            worker = Stdio(self, self.library)
        reply = worker.call("web_preview", project="test", revision=self.rev, backend="webgl2")
        self.assertNotIn("isError", reply, reply["content"][0])
        self.assertGreater(reply["structuredContent"]["preview"]["stats"]["calls"], 0)

    @unittest.skipUnless(os.getenv("PARALLAX_MCP_BROWSER_TEST") == "1", "Set PARALLAX_MCP_BROWSER_TEST=1 for Chrome")
    def test_browser_via_stdio_folder_focus_html_game_and_pause(self):
        with patch.dict(os.environ, PARALLAX_PROPOSALS_ONLY="1"):
            worker = Stdio(self, self.library)

        def render(**args):
            reply = worker.call("web_preview", project="test", revision=self.rev, backend="webgl2", **args)
            self.assertNotIn("isError", reply, reply["content"][0])
            frame = reply["structuredContent"]["preview"]
            image = base64.b64decode(reply["content"][1]["data"], validate=True)
            self.assertEqual(hashlib.sha256(image).hexdigest(), frame["sha256"])
            self.assertEqual(frame["backend"], "webgl2")
            self.assertGreater(frame["stats"]["calls"], 0)
            return frame

        (self.root / "main.js").write_text("throw new Error('must never run')")
        self.rev = self.call("web", web={**fixtures.GALLERY, "format": "folder"})["revision"]
        gallery = render(focus_id=1, viewport="phone", steps=[dict(frames=2, keys=["t", "g"])])
        self.assertEqual((gallery["selected"], gallery["grid"], gallery["width"]), (1, False, 390))
        bad = worker.call("web_preview", project="test", revision=self.rev, focus_id=99)
        self.assertTrue(bad["isError"])
        self.assertIn("focus_id", bad["content"][0]["text"])
        self.rev = self.call("web", web=fixtures.RUNNER)["revision"]
        paused = render(viewport="compact", steps=[dict(frames=4, keys=["Enter"]),
                                                  dict(frames=6, keys=["ArrowLeft"]),
                                                  dict(frames=4, keys=["Escape"])])
        self.assertEqual((paused["mode"], paused["width"], paused["tick"]), ("paused", 960, 20))
        self.assertEqual([s["mode"] for s in paused["trace"]], ["run", "run", "paused"])
        self.assertFalse((self.root / "builds").exists())
        self.assertFalse([p for p in self.library.iterdir() if p.name.startswith((".mcp-", ".parallax-work-"))])


if __name__ == "__main__":
    unittest.main()
