"""Rehearse a proposal-only builder and trusted lead in a NEW disposable library.

Run from a built Linux SDK with python3 -I -B tools/agent_rehearsal.py NEW_DIRECTORY.
This scripted diagnostic approves only its own fixed scene in that directory.
"""
import argparse
import base64
import contextlib
import json
import os
from pathlib import Path
import select
import subprocess
import sys


TOOLS = Path(__file__).resolve().parent
PYTHON = [sys.executable, "-I", "-B"]
PROJECT = "Sungate"


def require(condition, message):
    if not condition:
        raise ValueError(message)


@contextlib.contextmanager
def client(output, env, log, worker=False):
    """Speak the public newline-delimited MCP protocol, recording inputs and results."""
    role = "worker" if worker else "lead"
    session = dict(env, PARALLAX_PROPOSALS_ONLY="1" if worker else "0")
    if worker:
        session.pop("PARALLAX_REVIEW_LEAD", None)
    else:
        session["PARALLAX_REVIEW_LEAD"] = "1"
    with subprocess.Popen([*PYTHON, TOOLS / "parallax_mcp.py"], cwd=output,
                          env=session,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
        sequence = 0

        def rpc(method, **params):
            nonlocal sequence
            sequence += 1
            print(json.dumps(dict(jsonrpc="2.0", id=sequence, method=method, params=params)),
                  file=proc.stdin, flush=True)
            if not select.select([proc.stdout], [], [], 150)[0]:
                raise ValueError(f"{role} timed out waiting for {params.get('name', method)}")
            reply = json.loads(proc.stdout.readline())
            require(reply.get("id") == sequence and "result" in reply, reply.get("error", "Invalid reply"))
            return reply["result"]

        def call(tool, *, capture=None, **arguments):
            name = "project_" + tool
            require(name in tools, f"The {role} connection is missing {name}")
            if tool != "list":
                arguments["project"] = PROJECT
            result = rpc("tools/call", name=name, arguments=arguments)
            if result.get("isError"):
                raise ValueError(f"{role} {name} failed. {result['content'][0]['text']}")
            data = result["structuredContent"]
            if capture:
                images = [c for c in result["content"] if c["type"] == "image" and c["mimeType"] == "image/png"]
                require(len(images) == 1, f"{name} did not return one PNG")
                with (output / capture).open("xb") as dest:
                    dest.write(base64.b64decode(images[0]["data"], validate=True))
            print(json.dumps(dict(role=role, tool=name, arguments=arguments, result=data, capture=capture)),
                  file=log, flush=True)
            print(f"{role:6}  {name}", flush=True)
            return data

        try:
            hello = rpc("initialize", protocolVersion="2025-11-25", capabilities={},
                        clientInfo={"name": "parallax-rehearsal", "version": "1"})
            require("tools" in hello["capabilities"], "Missing MCP tools capability")
            print('{"jsonrpc":"2.0","method":"notifications/initialized"}', file=proc.stdin, flush=True)
            tools = {tool["name"]: tool for tool in rpc("tools/list")["tools"]}
            print(json.dumps(dict(role=role, initialize=hello, tools=sorted(tools))), file=log, flush=True)
            if worker:
                require("project_decide" not in tools, "Worker has review privileges")
                writes = {name for name, tool in tools.items() if not tool["annotations"]["readOnlyHint"]}
                require(writes == {"project_propose"}, "Expected a proposal-only worker")
            else:
                require("project_decide" in tools, "Review lead cannot decide proposals")
            require("group" in tools["project_query"]["inputSchema"]["properties"],
                    "Update the SDK to a build with group-aware project tools")
            yield call
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def gate(assets):
    """Return the intended final arrangement, with slot numbers discovered from the project."""
    slots = {Path(a["model"]).stem: a["slot"] for a in assets}

    def block(name, group, model, x, z, height):
        return dict(name=name, group="Sun Gate/" + group, slot=slots[model], x=x, z=z, height=height, yaw=0)

    yield block("Landing", "Bridge", "slab", 0, -2, 1)
    yield block("Approach", "Bridge", "slab", 0, 2, 1)
    for side, sign in (("West", -1), ("East", 1)):
        for i, height in enumerate((5, 4, 3)):
            yield block(f"{side} spire {i + 1}", f"{side}/Spires", "pillar", sign * (3 + 2 * i), -2, height)
        yield block(f"{side} screen", side, "wall", sign * 4, 0, 2)
        yield block(f"{side} guard", side, "pillar", sign * 3, 2, 3)
        yield block(f"{side} bastion", side, "cube", sign * 5, 2, 2)


def rehearse(output):
    require(output == output.resolve(), "Use a direct output path without links or parent traversal")
    output.mkdir(mode=0o700)
    library = output / "library"
    library.mkdir()
    env = dict(os.environ, PARALLAX_PROJECTS=str(library), PARALLAX_PROPOSALS_ONLY="0",
               SDL_VIDEODRIVER="offscreen", SDL_AUDIO_DRIVER="dummy")
    for key in ("HOME", "TMPDIR", "PARALLAX_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME"):
        directory = output / ("." + key.lower())
        directory.mkdir()
        env[key] = str(directory)

    with ((output / "trace.jsonl").open("x", encoding="utf-8") as log,
          client(output, env, log) as lead, client(output, env, log, worker=True) as worker):
        require(not lead("list")["projects"], "Expected a fresh project library")
        blank = lead("create", template="blank", world="grid", look="cinematic")
        require(worker("list")["projects"] == [PROJECT], "Worker cannot see the lead's project")
        require(worker("inspect") == blank and not blank["instances"], "Unexpected starting scene")
        rev = blank["revision"]
        survey = worker("sites", revision=rev, x=0, z=0, step=2)
        require(len(survey["sites"]) == 81 and all(site["dry"] for site in survey["sites"]), "Unsafe site")

        # Stage a sideways gate. The second task will rotate it to face +Z.
        intended = list(gate(blank["assets"]))
        build = [dict(item, op="add", x=-item["z"], z=item["x"], yaw=270) for item in intended]
        draft = worker("propose", revision=rev, author="Builder", task="Block out the two wings and bridge",
                       operations=build, capture="proposal.png")
        require(lead("inspect") == blank, "Submitting a proposal changed the saved scene")
        token = draft["token"]
        review = lead("review", token=token, revision=rev, difference=True, capture="review.png")
        require(review["token"] == token and review["revision"] == rev and
                review["state"] == "ready" and review["operations"] == build and
                review["difference"]["changed_pixels"] > 0, "Unexpected proposal or no visible new objects")
        decision = lead("decide", revision=rev, token=token, decision="approve")
        require(decision["decision"] == "approved" and decision["token"] == token and
                decision["revision"] != rev, "Expected approval of the reviewed token and a new revision")
        queue = worker("proposals")
        require(not queue["pending"] and any(r["token"] == token and r["decision"] == "approved"
                                            for r in queue["recent"]), "Missing lead approval")

        approved = worker("inspect")
        rev = approved["revision"]
        require(rev == decision["revision"], "The worker did not see the approved revision")
        rows = worker("query", revision=rev, group="Sun Gate")["matches"]
        ids = [row["id"] for row in rows]
        require(len(ids) == len(intended) and ids == review["added_ids"], "Missing or reordered descendants")
        deck = worker("query", revision=rev, group="Sun Gate/Bridge", name="approach")["matches"]
        require(rows[0]["name"] == "Landing" and deck == [rows[1]], "Unexpected bridge pivot or entrance")
        turn = [dict(op="transform", ids=ids, turns=1, dx=-2, dz=-2)]
        audit = worker("audit_site", revision=rev, operations=turn, id=deck[0]["id"])
        require(audit["footprint"]["clear"] and audit["approach"]["clear"], "Bridge entrance is blocked")

        # An independent art pass advances the revision while the group move is pending.
        base = lead("baseline", revision=rev, shot="vista", include_image=False)
        spire = next(row for row in rows if row["name"] == "West spire 1")
        art = lead("patch", revision=rev, operations=[dict(op="light", sun=3),
                   dict(op="material", slot=spire["slot"], roughness=3, metallic=8)])
        merged = lead("merge", revision=art["revision"], baseline=base["baseline"], operations=turn)
        final = worker("inspect")
        paint = final["assets"][spire["slot"]]
        require(final["revision"] == merged["revision"] and final["light"]["sun"] == 3 and
                (paint["roughness"], paint["metallic"]) == (3, 8), "Merge lost lighting or material edits")
        require(final["instances"] == [dict(item, id=i) for item, i in zip(intended, ids)],
                "Stable IDs, names, groups or transforms changed unexpectedly")
        require(worker("diagnose", revision=final["revision"])["status"] == "ok", "Check the diagnosis in trace.jsonl")
        worker("preview", revision=final["revision"], shot="vista", capture="final.png")
        # project_export smoke-renders the packaged player and verifies its inventory before publication.
        player = lead("export", revision=final["revision"])["player"]
        print(f"Passed. Open {library / PROJECT} in the editor or launch {library / player}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for the project, captures, trace and player")
    try:
        rehearse(parser.parse_args().output.absolute())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"Rehearsal failed. {error}")
