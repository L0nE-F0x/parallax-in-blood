"""Build an HTTP campaign from 2–12 saved Parallax guest projects in play order."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
import tempfile

SDK = Path(__file__).resolve().parents[1]
if __package__:
    from . import project_mcp as pm, web_export, web_package, web_serve
else:
    sys.path.insert(0, str(SDK / "tools"))
    import project_mcp as pm, web_export, web_package, web_serve


def build(projects, out):
    roots = [Path(os.path.abspath(p)) for p in projects]
    out = Path(os.path.abspath(out))
    pm.check(2 <= len(roots) <= 12, "Choose 2 to 12 levels.")
    pm.check(len(set(roots)) == len(roots), "Use a different saved project for each level.")
    pm.check(not os.path.lexists(out), "Choose an unused output folder.")
    pm.directory(out.parent)
    pm.check(all(root not in out.parents for root in roots), "Keep the campaign outside its projects.")
    with tempfile.TemporaryDirectory(prefix=".px-campaign-", dir=out.parent) as temp:
        destination = Path(temp) / "campaign"
        package = web_package.Folder(destination)
        levels, revisions, names = [], {}, set()
        total = 0
        for i, root in enumerate(roots):
            # Use the normal locked exporter, with identical pins and preflight.
            # Read only the immutable, verified data assets. No project scripts.
            with tempfile.TemporaryDirectory(dir=temp) as stage:
                folder = Path(stage) / "web"
                report = web_export.local(SDK, root, folder, output_format="folder")
                pm.check(report["mode"] in ("custom", "vale"), "Levels need Guest ABI v1 or Vale.")
                revisions[root] = report["revision"]
                files = web_serve.snapshot(folder)
                scene = json.loads(files[web_serve.MANIFEST])["scene"]
                config = json.loads(files[scene])
                pm.check(config["name"] not in names, "Use unique project names to separate saved scores.")
                names.add(config["name"])
                if i == 0:
                    page = files["index.html"].decode()
                    # Reuse the packaged stylesheet, title, notices and font.
                    boot, = (name for name in files if name.startswith("assets/") and name.endswith(".js"))
                    bootstrap = web_package.tags(boot)
                    pm.check(page.count(bootstrap) == 1, "Unexpected guest entrypoint.")
                sizes = {}
                for name, raw in files.items():
                    if not name.startswith("assets/") or name.endswith(".js"):
                        continue
                    if name not in package.files:
                        total += len(raw)
                        pm.check(total <= web_serve.BUDGET, f"Campaign exceeds {web_serve.BUDGET >> 20} MiB.")
                        package.write(name, raw)
                    if name.endswith((".json", ".wasm", ".mp3", ".glb")):
                        sizes[name] = len(raw)
                title = config.get("presentation", {}).get("title", config["name"])
                if config["mode"] == "vale":
                    title = "Lantern Vale"
                levels.append(dict(scene=scene, title=title, sizes=sizes))
                del files, raw
        doc = json.dumps(dict(levels=levels), sort_keys=True, separators=(",", ":"))
        scripts = web_export.modules(SDK / "browser", "vale/main.js", True)
        result = package.finish(page, bootstrap, doc, scripts, "vale/main.js", external_hint=True)
        web_serve.snapshot(destination)  # Same aggregate byte and integrity limits as preview.
        with ExitStack() as stack:
            for root in sorted(roots):
                stack.enter_context(pm.lock(root))
                pm.Project(root).expect(revisions[root])
            pm.publish(destination, out)
    return dict(player=str(out / "index.html"), **result, levels=[
        dict(title=level["title"], bytes=sum(level["sizes"].values()), revision=revisions[root])
        for root, level in zip(roots, levels)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="New campaign folder outside the projects")
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.projects, args.out), indent=2))
    except (ValueError, OSError, RecursionError) as exc:
        print("Campaign export failed.", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
