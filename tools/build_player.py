"""Build bin/player: the same app, linked with host/ and player/ in place of
every C file. It plays and exports grid projects. It has no Studio and no
islands, which stay with bin/parallax.

    BLOOD=/srv/blood python3 -B tools/build_player.py [output]

The sources are copied to bin/stage first, so the tree itself never changes.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def members(workspace):
    found = re.search(r"members: \[([^\]]*)\]", workspace)
    return [name for name in re.findall(r'"([^"]+)"', found.group(1)) if name != "."]


def without_c(package):
    """The root package with the Blood player and no C source."""
    text, cut = re.subn(r"\n\s*c_sources: \[[^\]]*\]", "", package)
    text, dep = re.subn(r"(deps: \[[^\]]*)\]", r'\1, Dep { name: "player", allow_ffi: true }]', text, count=1)
    text, libs = re.subn(r'"GL", |, "opengl32"|\n\s*frameworks: \["OpenGL"\]', "", text)
    if (cut, dep, libs) != (1, 1, 3) or '.c"' in text:
        raise SystemExit("package.blood has changed. Update tools/build_player.py.")
    return text


def stage(root, target):
    shutil.rmtree(target, ignore_errors=True)
    target.mkdir(parents=True)
    workspace = (root / "workspace.blood").read_text()
    for folder in [root] + [root / name for name in members(workspace)]:
        for source in folder.glob("*.blood"):
            if source.name.endswith("_tests.blood"):
                continue
            copy = target / source.relative_to(root)
            copy.parent.mkdir(exist_ok=True)
            shutil.copy2(source, copy)
    (target / "package.blood").write_text(without_c((root / "package.blood").read_text()))


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "bin/player").resolve()
    copy = ROOT / "bin/stage"
    stage(ROOT, copy)
    blood = os.environ.get("BLOOD", "blood")
    return subprocess.run([blood, "build", "--release", "parallax.main", "-o", str(out)], cwd=copy).returncode


if __name__ == "__main__":
    sys.exit(main())
