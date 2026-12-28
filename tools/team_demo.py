"""Run a local project lead and two restricted MCP clients. Leave edits for F4."""
import argparse
import base64
import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys

SDK = Path(__file__).resolve().parents[1]


@contextlib.contextmanager
def connection(library, restricted):
    env = dict(os.environ, PARALLAX_PROJECTS=str(library), PARALLAX_PROPOSALS_ONLY=str(int(restricted)))
    with subprocess.Popen([sys.executable, "-I", "-B", SDK / "tools/parallax_mcp.py"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True) as proc:
        sequence = 0

        def request(method, **params):
            nonlocal sequence
            sequence += 1
            print(json.dumps(dict(jsonrpc="2.0", method=method, id=sequence, params=params)),
                  file=proc.stdin, flush=True)
            response = json.loads(proc.stdout.readline())
            if response.get("id") != sequence or "error" in response:
                raise ValueError(response.get("error", "Unexpected response ID"))
            return response["result"]

        try:
            request("initialize")
            yield request
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def demonstrate(output):
    output.mkdir(mode=0o700)
    library = output / "library"
    library.mkdir()

    def call(client, name, tool, **args):
        result = client("tools/call", name="project_" + tool, arguments=dict(project="Quay", **args))
        if result.get("isError"):
            raise ValueError(result["content"][0]["text"])
        data = result["structuredContent"]
        with (output / (name + ".json")).open("x") as stream:
            json.dump(data, stream, indent=2)
        if len(result["content"]) > 1:
            with (output / (name + ".png")).open("xb") as stream:
                stream.write(base64.b64decode(result["content"][1]["data"], validate=True))
        print(f"{name} complete", flush=True)
        return data

    with (connection(library, False) as lead, connection(library, True) as light,
          connection(library, True) as builder):
        original = call(lead, "village", "create", template="tempest")
        rev = original["revision"]
        call(builder, "lamps", "query", role="scenery", model="lamp", near_id=1, radius=40)
        call(builder, "keeper-start", "preview", revision=rev, weather=85, safe_fx=True, shot="play")
        call(light, "weather", "propose", author="Lighting", task="Lift the village out of the storm",
             operations=[dict(op="light", exposure=4, sun=2)], shot="wide", focus_id=1,
             weather=85, safe_fx=True, revision=rev)
        geometry = [dict(op="edit", id=8, height=19, yaw=320)]
        draft = call(builder, "tower", "propose", author="Scenery", task="Raise the lookout above the rooftops",
                     operations=geometry, shot="wide", focus_id=1, revision=rev)
        call(light, "pending", "proposals")
        qa = call(light, "qa", "playtest", revision=rev, operations=geometry)
        if qa["status"] != "complete":
            raise ValueError("Staged playtest failed")
        call(light, "review", "review", revision=rev, token=draft["token"], difference=True)
        call(light, "profile", "profile", revision=rev, operations=geometry, frames=120, shot="wide", focus_id=1)
        if call(builder, "unchanged", "inspect") != original:
            raise ValueError("Saved project changed during the demo")
    print(f"Open {library / 'Quay'} in the Workbench and press F4.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A fresh local directory")
    try:
        demonstrate(parser.parse_args().output.absolute())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Team demo failed. {error}")
