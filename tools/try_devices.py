"""Five minutes with a real mouse, keyboard, gamepad and speakers.

    python3 tools/try_devices.py

It exports a small game with the Blood player, starts it, says what to press
and ticks off what arrives. SDL itself reports the input, so the player is the
one that ships. At the end it asks a few questions and writes everything to
bin/devices.txt. Needs bin/player (make bin/player). Nothing is installed, and
the game keeps its save in a temporary folder.
"""
import argparse
import datetime
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WALK = {4, 7, 22, 26, 79, 80, 81, 82}  # A D S W and the arrows, as SDL scancodes
# name, SDL event, and what its numbers must be
ITEMS = (
    ("mouse moved", "MOUSE_MOTION", lambda e: True),
    ("left mouse button", "MOUSE_BUTTON_DOWN", lambda e: e["button"] == 1),
    ("a walking key", "KEY_DOWN", lambda e: e["scancode"] in WALK),
    ("Space", "KEY_DOWN", lambda e: e["scancode"] == 44),
    ("E", "KEY_DOWN", lambda e: e["scancode"] == 8),
    ("P", "KEY_DOWN", lambda e: e["scancode"] == 19),
    ("M", "KEY_DOWN", lambda e: e["scancode"] == 16),
    ("F", "KEY_DOWN", lambda e: e["scancode"] == 9),
    ("gamepad found", "GAMEPAD_ADDED", lambda e: True),
    ("left stick, fully", "GAMEPAD_AXIS_MOTION", lambda e: e["axis"] < 2 and abs(e["value"]) > 30000),
    ("left stick, a little", "GAMEPAD_AXIS_MOTION", lambda e: e["axis"] < 2 and 7000 < abs(e["value"]) < 15000),
    ("button A (or cross)", "GAMEPAD_BUTTON_DOWN", lambda e: e["button"] == 0),
    ("button X (or square)", "GAMEPAD_BUTTON_DOWN", lambda e: e["button"] == 2),
    ("Start", "GAMEPAD_BUTTON_DOWN", lambda e: e["button"] == 6),
    ("direction pad", "GAMEPAD_BUTTON_DOWN", lambda e: 11 <= e["button"] <= 14),
    ("gamepad unplugged", "GAMEPAD_REMOVED", lambda e: True),
)
GUIDE = """
Turn the speakers on. A window with a small arena game opens now.
Take the steps in any order. This list ticks off what arrives.

  1  Title      Listen: there is music. Move the mouse over Quit, then click Start.
  2  Keyboard   Walk with WASD or the arrows. Space dashes, E swings.
  3  Mouse      Click to swing.
  4  Switches   F for full screen, F again to leave it. M for silence, M again for sound.
                P to pause, P again to go on.
  5  Gamepad    Plug it in while the game runs. Walk with the left stick, slowly and fast.
                A dashes, X swings, Start pauses. Choose Resume with the direction pad and A.
  6  Unplug     Pull the gamepad out while you walk. The game must pause.
  7  Close      Press Esc, then choose Quit.

No gamepad? Leave out steps 5 and 6.
"""
QUESTIONS = (
    "Was there music on the title screen?",
    "Did sounds and music play without crackling or gaps?",
    "Did swings and dashes sound at the moment you pressed?",
    "Did the figure do what you pressed on the keyboard and with the mouse?",
    "Did full screen fill the screen, and did the window come back?",
    "Did the picture move smoothly?",
    "Did the figure do what you did with the gamepad, slowly and fast?",
    "Did the game pause when you pulled the gamepad out?",
)


def event(line):
    found = re.match(r"SDL EVENT: SDL_EVENT_(\w+) \((.*)\)", line)
    if not found:
        return None
    return found[1], {k: int(v) for k, v in re.findall(r"(\w+)=(-?\d+)\b", found[2])}


def play(program, home):
    env = dict(os.environ, SDL_EVENT_LOGGING="2", XDG_DATA_HOME=str(home))
    if hook := env.get("LIVE_PRELOAD"):  # tools/test_live.py plays instead of a person
        env["LD_PRELOAD"] = hook
    seen, said = {}, []
    with subprocess.Popen([program], env=env, stderr=subprocess.PIPE, text=True, errors="replace") as game:
        for line in game.stderr:
            what = event(line)
            if what is None:
                said.append(line.rstrip())
                continue
            for name, kind, fits in ITEMS:
                if kind == what[0] and fits(what[1]):
                    if name not in seen:
                        print(f"  arrived  {name}", flush=True)
                    seen[name] = seen.get(name, 0) + 1
    return game.returncode, seen, said


def ask(question):
    try:
        answer = input(f"{question} [y/n, or a few words] ").strip()
    except EOFError:
        answer = ""
    return {"y": "yes", "n": "no", "": "no answer"}.get(answer.lower(), answer)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log", type=Path, default=ROOT / "bin/devices.txt", help="where to write the result")
    log = parser.parse_args().log.absolute()
    if not (ROOT / "bin/player").is_file():
        raise SystemExit("bin/player is missing. Run make bin/player first.")
    with tempfile.TemporaryDirectory(prefix="try-devices-") as work:
        work = Path(work)
        print("Preparing the game ...", flush=True)
        for command in (["px.py", "new", work / "try_it", "--template", "arena"],
                        ["player.py", work / "try_it", "--out", work / "game", "--host", "blood"]):
            made = subprocess.run([sys.executable, "-I", "-B", ROOT / "tools" / command[0], *command[1:]],
                                  capture_output=True, text=True)
            if made.returncode:
                raise SystemExit(made.stderr[-1500:] or made.stdout[-1500:])
        program = next(p for p in (work / "game/bin").iterdir() if p.suffix != ".px")
        print(GUIDE, flush=True)
        code, seen, said = play(program, work)
        digest = hashlib.sha256(program.read_bytes()).hexdigest()
    print("\nThe game has closed. A few questions. Enter alone skips one.")
    answers = [(q, ask(q)) for q in QUESTIONS]
    lines = [f"Devices tried on {datetime.datetime.now():%Y-%m-%d %H:%M}", f"Program {digest[:16]}, exit {code}", *said, "",
             *(f"{'arrived' if n in seen else 'NOT SEEN':9} {n}" + (f" ({seen[n]}x)" if n in seen else "") for n, _, _ in ITEMS),
             "", *(f"{q} {a}" for q, a in answers)]
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nThank you. Written to {log}")


if __name__ == "__main__":
    main()
