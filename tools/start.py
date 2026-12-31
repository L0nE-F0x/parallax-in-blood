"""px start: one command from an unpacked engine to a coding agent that can make games.

Agent setup writes only in the games folder. Studio has its own preferences directory.
"""
import base64
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import time

if __package__:
    from . import connect, project_mcp
else:
    import connect, project_mcp

ROOT = connect.ROOT
FOLDER = "ParallaxGames"
MARK = ".parallax/games.json"  # Tells that px made this folder.
CLIENTS = [k for k, c in connect.CLIENTS.items() if c.get("folder")]
# A launcher name need not match its project configuration key.
AGENTS = {
    "claude": ("claude-code", "claude"),
    "codex": ("codex", "codex"),
    "gemini": ("gemini", "gemini"),
    "agy": ("antigravity", "agy"),
    "opencode": ("opencode", "opencode"),
    "cursor": ("cursor", "cursor-agent"),
}
# What each distribution calls the libraries that Studio and the desktop player need.
PACKAGES = {"pacman": ("sudo pacman -S", {"libSDL3.so.0": "sdl3", "libGL.so.1": "libglvnd"}),
            "apt": ("sudo apt install", {"libSDL3.so.0": "libsdl3-0", "libGL.so.1": "libgl1"}),
            "dnf": ("sudo dnf install", {"libSDL3.so.0": "SDL3", "libGL.so.1": "libglvnd-glx"})}
BEGIN, END = "<!-- parallax: px start writes this part. Your own notes are safe outside it. -->", "<!-- /parallax -->"
GUIDE = """# Making games with Parallax

This folder holds games made with Parallax, a 3D game engine for desktop and browser. Each game is a folder in here. You work on them with the `project_*` tools of the MCP server named `parallax`. The person you help may never have made a game, so do the technical part yourself and speak plainly.

**Verify first.** In this client, call `project_list` with `{{"include_access":true}}`. Compare the library ID `{library_id}`, destination `{destination_id}`, agreed role and session type with setup. Stop on any mismatch. Recheck after restarting or changing access. For an existing game inspect its saved revision. Preserve the creator's idea. Ask only if it is missing.

**No project tools in this session?** Respect the client's trust decision. If local commands are permitted, use the exact one-shot command printed for this client during setup. Verify the same details and report temporary access. Never switch roles or folders to make a call succeed. Generator jobs require a persistent session. A worker can only read, test and propose changes to a saved game. Review in F4.

## How to work

1. **Look first.** `project_list` names the games and `project_inspect` shows one of them. Every change needs the `revision` you saw last. `project_inspect` with `operation=list` names all editing operations, and `operation=component` or another name explains one.
2. **Start from something that works.** `project_create` with `template=game` makes a small complete game. `valley`, `escape`, `arena`, `climb`, `runner` and `wide` are finished games to change. `valley` shows hills, a brook, meadows, evening light and sound beds together.
3. **Change it in batches.** `project_model` and `project_character` make models. `project_patch` places things and sets components, rules, texts and settings. `project_sound` adds sounds and `project_level` adds levels.
4. **Play it.** `project_check` finds what is broken and `project_playtest` plays the game. An expert run should win and an idle run should not.
5. **Look at it.** `project_preview` shows the start and `project_replay` shows moments of a real run. Judge the pictures yourself and improve what looks poor before you call it done.
6. **Hand it over.** `project_export` with `target=browser` writes a web page, and without `target` a desktop program. Its answer names the file in `player`, counted from this folder: `{games}`. Give the person the full path and the keys.

A long wish is many small rounds of steps 3 to 5. Show a picture after each big step. `project_history` and `project_revert` take back any change.

## Good to know

- Change games through the tools. Do not edit `scene.pxs` or `parallax.json` by hand, and leave `sdk/` in a game alone. It is a copy of the engine.
- Files from elsewhere go into `imports/` of that game. `project_add_asset` with `asset=project_file` opens models (GLB, glTF, FBX, COLLADA, OBJ, STL, PLY, 3MF, VRM, Blender files or a ZIP with one) and says what came in. `replace_model` takes the name of a model and puts a new version in its place. Sounds (WAV, MP3, OGG) go in with `project_sound`, pictures for a generator with `project_generate`.
- A scene holds 128 placed things and 24 models, and a game up to 12 levels. `large_world=true` in `project_patch` lifts the first limit for scenery.
- Streams and ponds with natural banks, water that flows, things that fall and float, hinges and ropes, crowds, large worlds that act near the player, characters that step and lean, people who act a scene, sun, haze and sunbeams, and your own pictures on the ground: these are the operations `stream`, `water`, `bodies`, `joints`, `crowd`, `streaming`, `figure`, `acting`, `atmosphere` and `ground` of `project_patch`. `project_inspect` with `operation=water` or another of these names shows the fields. Examples are in `{root}/SYSTEMS.md`.
- What components and rules cannot do, `project_code` can, in the language Blood. It needs the Blood compiler. One `Game` carries progress through up to 12 levels. Use `plan.levels` to test the whole run. Record `project_code`'s `save_format` before changing a packed type. See `SAVE_VERSION` in GAMECODE.md.
- Web pages need Node.js 22.7 or newer. Pictures from the browser also need Playwright and Chrome. Without them use the desktop pictures (`host=native` in `project_replay`) and the desktop export.
- The person can watch in the editor: `{start} studio{folder}` opens it with this folder. **Project → Follow saved edits** there shows each change you save.

## Guides

Search these for the part you need. They are long.

- `{root}/tools/MCP.md`: every tool. Start at "Make a game from nothing" and "Good to know".
- `{root}/STUDIO.md`: the editor, for questions of the person.
- `{root}/GAMECODE.md`: own rules in Blood.
- `{root}/WORLD.md`: large worlds.
- `{root}/BROWSER.md`: web pages and their limits."""
POINTER = """This folder holds games made with Parallax. Read AGENTS.md in this folder before you start.

{link}"""


# Also copied by Studio (graphics/welcome.h), without consent flags.
MESSAGE = ("Set up Parallax in Blood for me. Studio can stay closed. Show me the games folder and ask whether to edit games "
           "or only propose changes. Respect my trust decisions. After I agree, run {start} --agent{folder} --client CLIENT "
           "--role ROLE with this client's key and the chosen role (author or worker). Follow the checks it prints. Verify the "
           "folder, role and session through this client before saying ready. Keep my game idea and ask only if it is missing.")
PAGE = """
FOR THE AGENT

Read {games}/AGENTS.md. Use project_list with {{"include_access":true}} through this client.
Check library_id {library_id}, destination_id {destination_id}, role {role} and session persistent.
Stop on mismatch or declined trust. Recheck after restart. For an existing game, inspect its saved revision.
Only then describe the verified access. Keep the game idea. Ask what to build only if it is missing.
A worker may only propose changes to an existing saved game. The creator can review in F4.

If the tools are missing and local commands are permitted, check temporary access with
  {start} call project_list '{{"include_access":true}}'{scope}
Expect session one-shot. Use the same options on every call. Generator jobs need a persistent session.
  {start} call{scope}
  {start} call project_inspect{scope}
The first line of a tool result is JSON. Picture: and Sound: lines name local files. Use - for JSON on stdin.
To open Studio later, run {start} studio{folder}"""


def short(path):
    """A path as a person types it."""
    home = Path.home().resolve()
    if path != home and path.is_relative_to(home):
        return "~/" + shlex.quote(str(path.relative_to(home)))
    return shlex.quote(str(path))


def command():
    return shlex.quote(os.environ.get("PARALLAX_START") or str(ROOT / "start"))


def problem():
    """The first thing that keeps Parallax from working here, and what to do about it."""
    for name in ("play", "parallax", "forge", "character", "sound"):
        program = ROOT / "bin" / name
        if not program.is_file():
            return ("This copy of Parallax holds only the source, without its programs. Download the ready-made Linux build from "
                    "parallaxinblood.com, or build it as tools/PACK.md says.")
        if not os.access(program, os.X_OK):
            return f"The programs of Parallax lost their right to run. Give it back with: chmod +x {shlex.quote(str(ROOT / 'bin'))}/*"
        try:
            # The system's own loader then lists the libraries and starts nothing.
            found = subprocess.run([program], env={**os.environ, "LD_TRACE_LOADED_OBJECTS": "1", "LC_ALL": "C"},
                                   capture_output=True, text=True, timeout=20)
        except OSError:
            return "The programs in this download are for Linux on a 64-bit PC (x86-64). They do not run on this computer."
        said = found.stdout + found.stderr
        if old := re.search(r"version `GLIBC_([0-9.]+)' not found", said):
            return (f"This Linux is too old for the ready-made programs, which need glibc {old[1]}. Use a newer version of your "
                    "system, or build Parallax here as tools/PACK.md says.")
        if missing := re.findall(r"(\S+) => not found", said):
            for tool, (install, names) in PACKAGES.items():
                if shutil.which(tool) and all(m in names for m in missing):
                    return f"Parallax needs {' and '.join(missing)}. Install it with: {install} " + " ".join(names[m] for m in missing)
            return f"Parallax needs {' and '.join(missing)}. Install SDL 3 and OpenGL with the software manager of your system."
    return None


def with_block(text, block):
    """Put our part into a file of notes. Everything around it stays."""
    block = f"{BEGIN}\n{block}\n{END}"
    begin, end = text.find(BEGIN), text.find(END)
    if 0 <= begin < end:
        return text[:begin] + block + text[end + len(END):], bool((text[:begin] + text[end + len(END):]).strip())
    return (text.rstrip("\n") + "\n\n" if text.strip() else "") + block + "\n", bool(text.strip())


def words(games):
    # Always name the actual folder, including home. A shell may have PARALLAX_PROJECTS set.
    return {"start": shlex.quote(str(ROOT / "start")), "games": games, "root": ROOT,
            "folder": f" --folder {shlex.quote(str(games))}"}


def place(folder):
    path = Path(folder).expanduser() if folder else Path.home() / FOLDER
    connect.check(str(path).isprintable() and str(ROOT).isprintable(), "Choose a folder without control characters.")
    return path.resolve()


def studio_home(games):
    """Keep first-run preferences out of an empty library. Never create a setup marker here."""
    legacy = games / ".parallax"
    configured = os.environ.get("PARALLAX_HOME")
    if configured:
        home = Path(configured)
    elif any((legacy / f"studio-{name}.txt").is_file() for name in ("settings", "theme", "keys", "panels")):
        home = legacy
    else:
        home = Path.home() / ".local/share/parallax-in-blood/settings"
    problem = "Choose an absolute, writable PARALLAX_HOME directory without links."
    connect.check(home.is_absolute() and home.parent != home and ".." not in home.parts and str(home).isprintable(), problem)
    connect.check(not home.is_relative_to(games) or (home == legacy and legacy.is_dir()),
                  "Choose a PARALLAX_HOME outside the games folder.")
    try:
        for part in (*reversed(home.parents), home):
            connect.check(not part.is_symlink(), problem)
            if not part.is_dir():
                part.mkdir(mode=0o700, exist_ok=True)
    except OSError as error:
        raise ValueError(f"{problem} {error}") from None
    connect.check(os.access(home, os.R_OK | os.W_OK | os.X_OK), problem)
    return str(home)


def stamp():
    """Changes when the engine moves or is replaced."""
    return [str(ROOT)] + [(ROOT / n).stat().st_mtime_ns for n in ("bin/play", "bin/parallax", "tools/parallax_mcp.py")]


def marker(games, *, relink=False):
    path = games / MARK
    connect.check(path.resolve() == path, "The games marker must not be behind a link.")
    if not path.exists():
        return None, {}
    problem = "Cannot verify the games marker. Restore it or choose a new folder. Nothing was changed."
    try:
        raw = project_mcp.read(path, 65536)
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=project_mcp.unique)
    except (OSError, ValueError, RecursionError):
        raise ValueError(problem) from None
    connect.check(isinstance(data, dict) and data.get("made_by") == "px start", problem)
    # Original Summit markers have neither an identity nor any client bindings.
    if {"library_id", "destination_id", "clients"} & data.keys():
        clients = data.get("clients")
        connect.check(isinstance(clients, dict) and all(r in ("author", "worker") for r in clients.values())
                      and isinstance(data.get("library_id"), str) and re.fullmatch("[0-9a-f]{32}", data["library_id"]), problem)
        for key in ("destination_id", "verified_destination"):
            if key == "destination_id" or key in data:
                connect.check(isinstance(data.get(key), str) and re.fullmatch("[0-9a-f]{32}", data[key]), problem)
        connect.check(relink or data["destination_id"] == project_mcp.recorded_destination(games, data),
                      "The games folder may have been moved or copied. Reopen the original library. "
                      "If a drive changed at this same path, verify the folder with the creator before "
                      "using --relink-folder with --folder, --client and --role. Nothing was changed.")
    return raw, data


def client_key(name):
    key = AGENTS[name][0] if name in AGENTS else name
    connect.check(key in CLIENTS, "Choose --client " + ", ".join(CLIENTS) + ". No settings changed.")
    return key


def choose_client(args, ask, ui=None):
    if args.what in AGENTS:
        connect.check(not args.client or client_key(args.client) == client_key(args.what),
                      "The launch target and --client disagree. Choose one client.")
        connect.check(shutil.which(AGENTS[args.what][1]),
                      f"{args.what} was not found. Install it, sign in once, or use --message. Nothing was changed.")
        return client_key(args.what), args.what
    if args.client or not ask:
        return client_key(args.client), None
    installed = [key for key, (_, program) in AGENTS.items() if shutil.which(program)]
    choices = [client_key(key) for key in installed]
    choices += [key for key in CLIENTS if key not in choices]
    if ui:
        chosen = choices[ui.choose([connect.CLIENTS[key]["name"] for key in choices])]
    else:
        print("Choose a client. Installed launchers come first.")
        for i, key in enumerate(choices, 1):
            print(f"  {i}  {connect.CLIENTS[key]['name']}")
        answer = ask("Number, Enter for 1, or q to cancel > ").strip() or "1"
        connect.check(answer in map(str, range(1, len(choices) + 1)), "Cancelled. Nothing was changed.")
        chosen = choices[int(answer) - 1]
    return chosen, next((key for key in installed if client_key(key) == chosen), None)


def choose_role(args, ask, key, previous, ui=None):
    connect.check(previous != "lead", "This is a review lead. Keep its settings separate and use px connect.")
    role = args.role or previous
    if ui and not args.role:
        role = ui.access(connect.CLIENTS[key]["name"], previous)
    elif role is None and ask:
        answer = ask("1  Edit games    2  Propose changes    3  Decline > ").strip()
        role = {"1": "author", "2": "worker"}.get(answer)
        connect.check(role, "Access declined. Nothing was changed.")
    connect.check(role, f"Choose --client {key} --role author (edit games) or --role worker (propose only). "
                        "Confirm access with the creator first. Nothing was changed.")
    if previous == "worker" and role == "author":
        approved = args.allow_upgrade
        if not approved and ask:
            if ui:
                ui.show("confirm", connect.CLIENTS[key]["name"], role)
            approved = ask("Allow direct edits here? [y/N] ").strip().lower() in ("y", "yes")
        connect.check(approved, "Proposal-only access was kept. To widen it, confirm with the creator and use "
                                "--role author --allow-upgrade.")
    if role == "author":
        connect.check(os.environ.get("PARALLAX_PROPOSALS_ONLY", "0") == "0",
                      "This session is proposal-only. Do not grant edit access from it.")
    return role


def settings(games, key):
    """Read only the chosen entry. Pin the exact bytes for connect.save's conflict check."""
    client = connect.CLIENTS[key]
    path = connect.target(client, games, None)
    connect.check(path in {games / name for name in client["folder"]}, "Use a client settings file without links.")
    old = connect.current(path)
    if old is not None:
        connect.check(path.stat().st_nlink == 1, "Use a client settings file without hard links.")
    text = (old or b"").decode("utf-8")
    entry = connect.saved_entry(client, text)
    if entry is not None:
        env = entry.get(client.get("env_field", "env"), {})
        connect.check(env.get("PARALLAX_PROJECTS") == str(games),
                      "The saved entry points to a different or unknown library. Check the selected folder.")
        connect.check(env.get("PARALLAX_CLIENT", key) == key, "The existing client binding does not match.")
    return path, old, text, entry


def plan(games, key, current, server, values):
    """Validate the selected file and guide blocks before the first write."""
    path, old, text, _ = current
    client = connect.CLIENTS[key]
    new, before, _ = connect.edited(client, text, server)
    ours = before is not None and connect.edited(client, "", server)[0].split() == new.split()
    files = [(path, old, new.encode(), not ours)]
    for name, text in (("AGENTS.md", GUIDE), ("CLAUDE.md", POINTER), ("GEMINI.md", POINTER)):
        path = games / name
        connect.check(path.resolve() == path, f"Check the link at {name} before setup.")
        old = connect.current(path)
        link = "@AGENTS.md" if name == "CLAUDE.md" else "@./AGENTS.md"
        new, theirs = with_block((old or b"").decode("utf-8"), text.format(**values, link=link))
        files.append((path, old, new.encode(), theirs))
    return [row for row in files if row[1] != row[2]]


def setup(args, games, ask, ui=None):
    connect.check(games == ROOT / "projects" or not games.is_relative_to(ROOT) and not ROOT.is_relative_to(games),
                  "Keep your games apart from the engine. Choose another place with --folder.")
    connect.check(not games.exists() or games.is_dir(), f"{games} is a file. Choose another place with --folder.")
    if args.relink_folder:
        connect.check(args.folder and args.client and args.role and not args.what,
                      "To renew access, confirm --folder, --client and --role. Nothing was changed.")
    initial = project_mcp.destination_id(games) if games.is_dir() else None
    raw, was = marker(games, relink=args.relink_folder)
    if args.relink_folder:
        connect.check(was.get("destination_id"), "Only a previously configured games folder can be relinked.")
    unfamiliar = games.exists() and not was and any(games.iterdir()) and not args.yes
    if not ui or unfamiliar or args.role and (args.client or args.what):
        print(f"Parallax in Blood\nGames folder   {games}")
    if unfamiliar:
        print(f"{short(games)} already has files in it. Confirm this is your games folder before adding settings.")
        answer = ask("Use this folder? [y/N] ") if ask else ""
        connect.check(answer.strip().lower() in ("y", "yes"),
                      "Nothing was changed. Choose --folder DIR or add --yes only with the creator's consent.")

    if args.what == "studio":
        connect.check(not args.client and not args.role, "Choose a client separately from opening Studio.")
        home = studio_home(games)
        games.mkdir(parents=True, exist_ok=True)
        print("Opening Studio.", flush=True)
        return os.execve(ROOT / "bin/parallax", ["parallax", "--hub"],
                         dict(os.environ, PARALLAX_PROJECTS=str(games), PARALLAX_HOME=home))

    key, launch = choose_client(args, ask, ui)
    name = connect.CLIENTS[key]["name"]
    if not ui or args.role:
        print(f"Client         {name}")
    # Existing clients never inherit another client's access, even during a move or repair.
    clients = was.get("clients", {}).copy()
    changed = []
    try:
        current = settings(games, key) if games.exists() else None
        saved = connect.entry_role(current[3]) if current else None
        existing = current[3] if current else None
        env = (existing or {}).get(connect.CLIENTS[key].get("env_field", "env"), {})
        bound = env.get("PARALLAX_DESTINATION_ID")
        old = was.get("destination_id")
        changed_folder = bool(old and old != project_mcp.recorded_destination(games, was))
        stale = bool(old and bound and bound != old)
        if args.relink_folder:
            # settings() already matched this client's exact folder path.
            # A failed write can leave this client ahead of the marker.
            connect.check((changed_folder or stale) and saved and env.get("PARALLAX_LIBRARY_ID") == was["library_id"]
                          and env.get("PARALLAX_CLIENT") == key and bound,
                          "Relink needs the original settings for this client and a changed destination. Nothing was changed.")
        else:
            connect.check(not (stale or changed_folder), "This client was set up for another destination. Verify the folder with the creator "
                          "and reconnect this client with --relink-folder, --folder, --client and --role.")
        previous = saved or clients.get(key)
        if clients.get(key) == "worker" and saved == "author":
            previous = "worker"  # A manual config edit alone cannot expand a recorded grant.
        role = choose_role(args, ask, key, previous, ui)
        server = connect.server_entry(games, role)
        print("Access         " + ("Propose changes" if role == "worker" else "Edit games") + " in this folder")
        games.mkdir(parents=True, exist_ok=True)
        if current is None:
            current = settings(games, key)
            connect.check(current[1] is None, "The settings appeared during setup. Check them and try again.")
        library = was.get("library_id") or secrets.token_hex(16)
        stable = project_mcp.destination_id(games)
        connect.check(initial in (None, stable), "The games folder changed during setup. Check the folder and retry.")
        destination = project_mcp.recorded_destination(games, was)
        connect.check(not old or changed_folder or destination == old, "The games folder changed during setup. Check the folder and retry.")
        if changed_folder:
            # The creator confirmed just one client at this location.
            # Existing grants on the other drive do not transfer.
            clients = {}
            destination = stable
        clients[key] = role
        values = dict(words(games), library_id=library, destination_id=destination, role=role)
        values["scope"] = f" --client {key} --role {role} --library-id {library}" + values["folder"]
        binding = {"PARALLAX_CLIENT": key, "PARALLAX_LIBRARY_ID": library, "PARALLAX_DESTINATION_ID": destination}
        bound = {**server, "env": {**server["env"], **binding}}
        files = plan(games, key, current, bound, values)
        snapshot = stamp()
        data = {**was, "made_by": "px start", "engine": str(ROOT), "library_id": library,
                "destination_id": destination, "clients": clients, "works": snapshot}
        if destination != stable:
            # Only the exact previous ID reaches here before the first upgrade.
            # Keeping it avoids rewriting any other client's configuration.
            data["verified_destination"] = stable
        else:
            data.pop("verified_destination", None)
        if files or args.what is None or was.get("works") != snapshot:
            print("Checking the engine with a temporary game.", flush=True)
            connect.check(connect.report(server), "Engine check failed. Fix the first missing requirement and retry.")
        else:
            print("Previous engine check applies to this unchanged build.")
        if was != data:
            encoded = (json.dumps(data, indent=2) + "\n").encode()
            connect.check(len(encoded) <= 65536, "Games marker is too large. Restore the previous marker.")
            files.append((games / MARK, raw, encoded, False))
        for path, old, new, backup in files:
            connect.check(games.resolve() == games and project_mcp.destination_id(games) == stable,
                          "The games folder changed during setup. Check the folder and retry.")
            connect.save(path, old, new, keep=backup)
            changed.append(str(path.relative_to(games)))
        project_mcp.check_binding(games, role, key, library, destination)
    except (ValueError, OSError) as error:
        result = "Changed files: " + ", ".join(changed) if changed else "No settings were written."
        print(f"{name} setup stopped. {error}\n{result} Check this client's settings and retry.", file=sys.stderr)
        return 1
    note = "Only this client is connected here. Reconfirm any others separately." if changed_folder else "Other clients were left alone."
    print(f"Settings       {name} " + ("prepared" if changed else "unchanged") + ". " + note)
    print(f"Library ID     {library}\nDestination ID {destination}\nExpected role  {role}")
    if ui:
        ui.show("waiting", name, role)
    else:
        print(f"Waiting for {name} to read the library. Respect its folder and server trust prompts.")
    if launch:
        print(f"Opening {name}. Ask for project_list with include_access=true.", flush=True)
        os.chdir(games)
        os.execvp(AGENTS[launch][1], [AGENTS[launch][1]])
    if args.agent:
        print(PAGE.format(**values))
    else:
        print(f"Open {name} in {short(games)}. Verify project_list with include_access=true before editing.")
    return 0


def run(args, ask=None):
    connect.check(os.name == "posix", "Parallax needs Linux for now. Nothing was changed.")
    connect.check(not (args.what and (args.agent or args.message)), "--agent and --message open nothing. Leave out the name.")
    games = place(args.folder)
    if args.message:
        print(MESSAGE.format(**words(games)))
        return 0
    if trouble := problem():
        print(f"{trouble}\nThen run {command()} again. Nothing was changed.")
        return 1
    if not args.folder and os.environ.get("PARALLAX_PROJECTS"):
        connect.check(place(os.environ["PARALLAX_PROJECTS"]) == games,
                      "The current project library differs from the default. Confirm the target with --folder DIR.")
    prompt = None if args.agent else ask or (input if sys.stdin.isatty() and sys.stdout.isatty() else None)
    try:
        if prompt is not input or args.what == "studio":
            return setup(args, games, prompt)
        # Import terminal-only code only for a person at an interactive prompt.
        if __package__:
            from . import direct_input
        else:
            import direct_input
        ui = direct_input.Terminal(games, args.plain)
        while True:
            try:
                return setup(args, games, prompt, ui)
            except direct_input.Back:
                continue
            except direct_input.Cancelled:
                print("Cancelled. Nothing was changed.", file=sys.stderr)
                return 1
    except (EOFError, KeyboardInterrupt):
        print("Setup interrupted. Recheck settings before retrying.", file=sys.stderr)
        return 1


# One tool at a time, for an agent whose session began before the connection was there

def call(args):
    connect.check(os.name == "posix", "Parallax needs Linux for now.")
    key = client_key(args.client)
    games = place(args.folder)
    _, saved = marker(games)
    connect.check(saved.get("library_id") == args.library_id and saved.get("engine") == str(ROOT),
                  "Wrong library or engine. Rerun setup in the intended games folder and check its library ID.")
    binding = {"PARALLAX_CLIENT": key, "PARALLAX_LIBRARY_ID": args.library_id,
               "PARALLAX_DESTINATION_ID": saved.get("destination_id")}
    connect.check(all(os.environ.get(k, v) == v for k, v in binding.items()),
                  "Current session belongs to a different client or games folder. Check the setup instructions.")
    connect.check(os.environ.get("PARALLAX_REVIEW_LEAD", "0") == "0" and
                  (args.role == "worker" or os.environ.get("PARALLAX_PROPOSALS_ONLY", "0") == "0"),
                  "Current access does not match the requested one-shot role. Check the running client.")
    project_mcp.check_binding(games, args.role, key, args.library_id, saved.get("destination_id"))
    os.environ.update(binding, PARALLAX_PROJECTS=str(games), **connect.ROLES[args.role])
    if __package__:
        from . import parallax_mcp
    else:
        import parallax_mcp
    server = parallax_mcp.Server(one_shot=True)

    def ask(method, **params):
        reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        connect.check("result" in reply, reply.get("error", {}).get("message", "The tool refused."))
        return reply["result"]

    ask("initialize")
    tools = {t["name"]: t for t in ask("tools/list")["tools"]}
    if args.tool is None:
        for name, tool in tools.items():
            print(f"{name:24}{tool['description']}")
        return 0
    connect.check(args.tool in tools, f"There is no tool {args.tool} for this role. List tools with the same access options.")
    if args.arguments is None:
        tool = tools[args.tool]
        print(f"{args.tool}: {tool['description']}\n" + json.dumps(tool["inputSchema"], separators=(",", ":")))
        print("Now give the arguments as JSON, or '{}' for none.")
        return 0
    text = sys.stdin.read() if args.arguments == "-" else args.arguments
    try:
        arguments = json.loads(text)
        connect.check(isinstance(arguments, dict), "")
    except (ValueError, RecursionError) as error:
        raise ValueError(f"The arguments are not a JSON object. {error}") from error
    # A generator reports to the process that started it, and this one ends now.
    connect.check(args.tool != "project_generate" or not arguments.keys() & {"picture", "text", "job"},
                  "Generating a model takes longer than one call. It needs the tools themselves, so open your agent again in "
                  f"{games}. project_model and project_character work here.")
    result = ask("tools/call", name=args.tool, arguments=arguments)
    if result.get("isError"):
        if "structuredContent" in result:
            print(json.dumps(result["structuredContent"], separators=(",", ":")))
        said = result["content"][0]["text"]
        print(said + (f" Looked in {games}." if said.startswith("There is no project") else ""), file=sys.stderr)
        return 1
    print(json.dumps(result["structuredContent"], separators=(",", ":")))
    for part in result["content"]:
        if part["type"] in ("image", "audio"):
            folder = games / ".parallax/pictures"
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            kind = "Picture" if part["type"] == "image" else "Sound"
            path = folder / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09}-{args.tool}{'.png' if kind == 'Picture' else '.wav'}"
            path.write_bytes(base64.b64decode(part["data"]))
            print(f"{kind}: {path}")
            for old in sorted(folder.iterdir())[:-200]:  # Enough to look back, without filling the disk.
                old.unlink()
    return 0
