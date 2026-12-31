"""px connect: how a coding agent reaches Parallax, client by client.

Printing changes nothing. --write edits one named file after showing the change. --check starts the server
as a client does and tries each part in a temporary library. Nothing here uses the network.
"""
import copy
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import tomllib

ROOT = Path(__file__).resolve().parents[1]
# Printed for a person to copy. There may be no px on the search path.
PX = shlex.join(["python3", "-I", "-B", str(ROOT / "tools/px.py"), "connect"])
NAME = "parallax"
SLOW = 600  # Seconds. An export plays its proof several times, and some clients stop a tool after one minute.
ROLES = {"author": {}, "worker": {"PARALLAX_PROPOSALS_ONLY": "1"}, "lead": {"PARALLAX_REVIEW_LEAD": "1"}}
ROLE_FLAGS = {flag for flags in ROLES.values() for flag in flags}
MANAGED = {"PARALLAX_CLIENT", "PARALLAX_LIBRARY_ID", "PARALLAX_DESTINATION_ID"}
# Many clients start a server with a short list of variables. These would be lost, so the entry carries them.
KEEP = ("PARALLAX_CHROME", "PARALLAX_PLAYWRIGHT", "PARALLAX_PREVIEW_VULKAN", "DRI_PRIME", "__NV_PRIME_RENDER_OFFLOAD",
        "__GLX_VENDOR_LIBRARY_NAME", "__VK_LAYER_NV_optimus", "__EGL_VENDOR_LIBRARY_FILENAMES",
        "PARALLAX_AI", "PARALLAX_GENERATORS")
# What the official MCP TypeScript SDK passes on by itself (src/client/stdio.ts, read 2026-12-28).
PASSED = ("HOME", "LOGNAME", "PATH", "SHELL", "TERM", "USER")


def plain(s):
    return {"command": s["command"], "args": s["args"], "env": s["env"]}


def typed(s):
    return {"type": "stdio", **plain(s)}


# Every format was read in the client's own documentation on 2026-12-28, at the address in "source".
#   home, folder  the file for all projects, and the one inside a project folder. Several names: use the one there.
#   keys          where the entry belongs in that file
#   command       the client's own way to add it, only where its page shows the options used here
CLIENTS = {
    "claude-code": {
        "name": "Claude Code", "source": "https://code.claude.com/docs/en/mcp",
        # The file for all projects, ~/.claude.json, also holds the state of running sessions. Leave it to `claude`.
        "folder": (".mcp.json",), "keys": ("mcpServers",), "entry": plain,
        "command": lambda s: ["claude", "mcp", "add", *(x for k, v in s["env"].items() for x in ("--env", f"{k}={v}")),
                              "--scope", "user", NAME, "--", s["command"], *s["args"]]},
    "codex": {
        "name": "Codex", "source": "https://learn.chatgpt.com/docs/extend/mcp",
        "home": (".codex/config.toml",), "folder": (".codex/config.toml",), "keys": ("mcp_servers",),
        # The default stops a tool after 60 seconds.
        "entry": lambda s: {**plain(s), "tool_timeout_sec": SLOW}, "format": "toml"},
    "gemini": {
        "name": "Gemini CLI", "source": "https://geminicli.com/docs/tools/mcp-server/",
        "home": (".gemini/settings.json",), "folder": (".gemini/settings.json",), "keys": ("mcpServers",),
        "entry": plain, "note": "Its page says that Antigravity CLI replaced it for unpaid and Google One accounts."},
    "antigravity": {
        "name": "Antigravity", "source": "https://antigravity.google/docs/mcp",
        "home": (".gemini/config/mcp_config.json",), "folder": (".agents/mcp_config.json",), "keys": ("mcpServers",),
        # The default stops a tool after 180 seconds.
        "entry": lambda s: {**plain(s), "timeoutSeconds": SLOW}},
    "cursor": {
        # cursor.com/docs/mcp leads to this page, which calls the product Grok Build and keeps the file names.
        "name": "Cursor", "source": "https://docs.grok.com/build/agents-window/mcp",
        "home": (".cursor/mcp.json",), "folder": (".cursor/mcp.json",), "keys": ("mcpServers",), "entry": typed},
    "vscode": {
        "name": "VS Code", "source": "https://code.visualstudio.com/docs/agents/reference/mcp-configuration",
        # The page gives no path for the personal file, only this command.
        "folder": (".vscode/mcp.json",), "keys": ("servers",), "entry": typed,
        "command": lambda s: ["code", "--add-mcp", json.dumps({"name": NAME, **typed(s)}, ensure_ascii=False)]},
    "windsurf": {
        # Windsurf took this name on 2026-06-02 (docs.devin.ai/desktop/devin-desktop-faq).
        "name": "Windsurf, now Devin Desktop", "source": "https://docs.devin.ai/cli/extensibility/mcp/configuration",
        "home": (".config/devin/mcp_config.json",), "folder": (".devin/mcp_config.json",), "keys": ("mcpServers",),
        "entry": plain},
    "zed": {
        # The path is on zed.dev/faq.
        "name": "Zed", "source": "https://zed.dev/docs/ai/mcp",
        "home": (".config/zed/settings.json",), "keys": ("context_servers",), "entry": plain},
    "opencode": {
        "name": "OpenCode", "source": "https://opencode.ai/docs/mcp-servers/",
        "home": (".config/opencode/opencode.json", ".config/opencode/opencode.jsonc"),
        "folder": ("opencode.json", "opencode.jsonc"), "keys": ("mcp", "servers"), "env_field": "environment",
        "entry": lambda s: {"type": "local", "command": [s["command"], *s["args"]], "environment": s["env"]},
        "note": "This is the format of OpenCode 2."},
    "goose": {
        "name": "Goose", "source": "https://goose-docs.ai/docs/guides/config-files",
        "home": (".config/goose/config.yaml",), "keys": ("extensions",), "format": "yaml",
        "entry": lambda s: {"type": "stdio", "name": NAME, "enabled": True, "cmd": s["command"], "args": s["args"],
                            "env_keys": [], "envs": s["env"], "timeout": SLOW}},
    "lm-studio": {
        # Its page says that it follows Cursor's notation. The path is on lmstudio.ai/blog/mcp.
        "name": "LM Studio", "source": "https://lmstudio.ai/docs/app/mcp",
        "home": (".lmstudio/mcp.json",), "keys": ("mcpServers",), "entry": plain},
    "stdio": {
        "name": "Any other client", "source": "https://modelcontextprotocol.io/specification/2025-11-25/basic/transports",
        "keys": ("mcpServers",), "entry": plain,
        "note": "Many clients read this form. In others, enter the same command, arguments and variables."},
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def server_entry(projects=None, role="author"):
    library = Path(os.path.abspath(projects or os.environ.get("PARALLAX_PROJECTS") or ROOT / "projects"))
    env = {"PARALLAX_PROJECTS": str(library), **ROLES[role], **{k: os.environ[k] for k in KEEP if os.environ.get(k)}}
    entry = {"command": sys.executable or "python3", "args": ["-I", "-B", str(ROOT / "tools/parallax_mcp.py")], "env": env}
    for text in (entry["command"], *entry["args"], *env.values()):
        # Clients replace $NAME, ${NAME} or {env:NAME} inside these strings, each in its own way.
        check(text.isprintable() and not set("${}") & set(text),
              f"Coding agents would misread this path, because of $, {{, }} or a control character: {text!r}")
    return entry


def library_note(server):
    library = Path(server["env"]["PARALLAX_PROJECTS"])
    if not library.is_dir():
        return f"The project library does not exist yet. Make it first: mkdir -p {shlex.quote(str(library))}"
    if library.resolve() != library:
        return f"The project library must not be behind a link. Use --projects {shlex.quote(str(library.resolve()))}"
    return None


# Writing the three formats

def toml(path, table):
    """One table and the tables inside it. JSON strings, numbers and lists are also TOML."""
    def key(k):
        return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k, ensure_ascii=False)
    lines = ["[" + ".".join(map(key, path)) + "]"]
    lines += [f"{key(k)} = {json.dumps(v, ensure_ascii=False)}" for k, v in table.items() if not isinstance(v, dict)]
    for k, v in table.items():
        if isinstance(v, dict):
            lines += ["", *toml((*path, k), v)]
    return lines


def yaml(entry):
    """JSON strings and lists are also YAML."""
    lines = ["extensions:", f"  {NAME}:"]
    for k, v in entry.items():
        if isinstance(v, dict) and v:
            lines += [f"    {k}:", *(f"      {a}: {json.dumps(b, ensure_ascii=False)}" for a, b in v.items())]
        else:
            lines.append(f"    {k}: {json.dumps(v, ensure_ascii=False)}")
    return lines


def snippet(client, entry):
    if client.get("format") == "toml":
        return "\n".join(toml((*client["keys"], NAME), entry))
    if client.get("format") == "yaml":
        return "\n".join(yaml(entry))
    for key in reversed((*client["keys"], NAME)):
        entry = {key: entry}
    return json.dumps(entry, indent=2, ensure_ascii=False)


# Changing one entry in a file that belongs to a person. Every other character stays.

TOKEN = re.compile(r'(?P<skip>[\s\ufeff]+|//[^\n]*|/\*.*?\*/)|"(?:[^"\\\x00-\x1f]|\\.)*"|[{}\[\]:,]|[^\s{}\[\]:,"/]+', re.S)


def parse(text):
    """Read JSON with comments and trailing commas. Also tell where every value and object stands."""
    found, at = [], 0
    while at < len(text):
        m = TOKEN.match(text, at)
        if not m:
            raise ValueError("unexpected character")
        if m.lastgroup != "skip":
            found.append((m[0], m.start(), m.end()))
        at = m.end()
    found.append(("", at, at))
    values, objects, at = {}, {}, 0

    def value(path):
        nonlocal at
        token, start, _ = found[at]
        at += 1
        if token not in ("{", "["):
            return json.loads(token)
        out, close, first, last = ({}, "}", None, None) if token == "{" else ([], "]", None, None)
        while found[at][0] != close:
            if close == "}":
                key = json.loads(found[at][0])
                if not isinstance(key, str) or key in out or found[at + 1][0] != ":":
                    raise ValueError("bad or repeated name")
                first = found[at][1] if first is None else first
                at += 2
                begin = found[at][1]
                out[key] = value((*path, key))
                last = found[at - 1][2]
                values[(*path, key)] = begin, last
            else:
                out.append(value((*path, len(out))))
            if found[at][0] == ",":
                at += 1
            elif found[at][0] != close:
                raise ValueError("missing comma")
        objects[path] = start, found[at][1], first, last, found[at - 1][0] == ","
        at += 1
        return out

    doc = value(())
    if found[at][0]:
        raise ValueError("text after the end")
    return doc, values, objects


def with_entry(doc, keys, entry):
    doc = copy.deepcopy(doc)
    node = doc
    for key in keys[:-1]:
        node = node.setdefault(key, {})
        check(isinstance(node, dict), f'"{key}" holds something else than a list of servers.')
    node[keys[-1]] = entry
    return doc


def merged(old, entry):
    """Keep custom settings, setup bindings and explicit off flags. The caller resolved the role."""
    if not isinstance(old, dict):
        return entry
    entry = {**old, **entry}
    for key in ("env", "environment"):
        if key in entry and isinstance(old.get(key), dict):
            entry[key] = {**{k: v for k, v in old[key].items() if k not in ROLE_FLAGS or v == "0"}, **entry[key]}
    return entry


def lookup(doc, keys):
    for key in keys:
        doc = doc.get(key) if isinstance(doc, dict) else None
    return doc


def entry_role(entry):
    """Read the local role without letting malformed settings turn into author access."""
    if entry is None:
        return None
    check(isinstance(entry, dict), "the parallax entry must be an object")
    check(not ({"env", "environment"} <= entry.keys() or "envs" in entry or ROLE_FLAGS & entry.keys()),
          "the parallax entry has ambiguous environment settings")
    env = entry.get("env", entry.get("environment", {}))
    check(isinstance(env, dict) and all(isinstance(k, str) and k and "=" not in k and "\0" not in k
                                        and isinstance(v, str) and "\0" not in v for k, v in env.items()),
          "the parallax environment must map variable names to strings")
    for flag in ROLE_FLAGS:
        check(env.get(flag, "0") in ("0", "1"), f'{flag} must be "0" or "1"')
    active = [role for role, fields in ROLES.items() if fields and fields.items() <= env.items()]
    check(len(active) < 2, "the parallax entry requests both worker and review lead access")
    return active[0] if active else "author"


def read_json(text):
    if not text.strip("\ufeff \t\r\n"):
        text = "{}\n"
    try:
        doc, values, objects = parse(text)
        check(isinstance(doc, dict), "")
    except (ValueError, IndexError, RecursionError) as error:
        raise ValueError("this is not a JSON object that px can read") from error
    return text, doc, values, objects


def read_toml(text):
    try:
        return tomllib.loads(text)
    except (ValueError, RecursionError) as error:
        raise ValueError("this is not TOML that px can read") from error


def saved_entry(client, text):
    """Return the validated parallax entry, or None only when its key is absent."""
    check(client.get("format") != "yaml", "px cannot read YAML settings")
    node = read_toml(text) if client.get("format") == "toml" else read_json(text)[1]
    for key in (*client["keys"], NAME):
        if key not in node:
            return None
        node = node[key]
        check(isinstance(node, dict), f'"{key}" must be an object')
    check(not ({"env", "environment"} - {client.get("env_field", "env")}) & node.keys(),
          f'check the environment field for {client["name"]}')
    entry_role(node)
    return node


def edit_json(text, keys, entry):
    text, doc, values, objects = read_json(text)
    entry = merged(lookup(doc, keys), entry)
    want = with_entry(doc, keys, entry)
    newline = "\r\n" if "\r\n" in text else "\n"
    unit = next(iter(re.findall(r"(?m)^([ \t]+)[^\s]", text)), "  ")

    def margin(pos):
        line = text[text.rfind("\n", 0, pos) + 1:pos]
        return line[:len(line) - len(line.lstrip())], not line.strip()

    def dump(value, indent):
        return json.dumps(value, indent=unit, ensure_ascii=False).replace("\n", newline + indent)

    depth = len(keys)
    while keys[:depth] not in values and keys[:depth] not in objects:
        depth -= 1
    if depth == len(keys):
        start, end = values[keys]
        return text[:start] + dump(entry, margin(start)[0]) + text[end:], want
    start, close, first, last, comma = objects[keys[:depth]]
    indent, alone = margin(first) if first is not None else ("", False)
    if not alone:
        indent = margin(start)[0] + unit
    for key in reversed(keys[depth + 1:]):
        entry = {key: entry}
    end = len(text[:close].rstrip())  # After the last value and any comment behind it.
    head = text[:end] if last is None or comma else text[:last] + "," + text[last:end]
    tail = text[end:close] if "\n" in text[end:close] else newline + margin(start)[0]
    member = json.dumps(keys[depth], ensure_ascii=False) + ": " + dump(entry, indent)
    return head + newline + indent + member + ("," if comma else "") + tail + text[close:], want


def edit_toml(text, keys, entry):
    doc = read_toml(text)
    entry = merged(lookup(doc, keys), entry)
    want = with_entry(doc, keys, entry)
    newline = "\r\n" if "\r\n" in text else "\n"
    try:
        block = newline.join(toml(keys, entry)) + newline
    except TypeError as error:
        raise ValueError("the entry holds dates or other values that px does not write") from error
    ours = re.compile(r"[ \t]*\[" + r"\.".join(map(re.escape, keys)) + r"(?:\.[^\]\n]*)?\][ \t]*(?:#[^\n]*)?\r?\n?")
    out, place, inside, pending = [], None, False, []
    for line in text.splitlines(keepends=True):
        if re.match(r"[ \t]*\[", line):
            now = bool(ours.fullmatch(line))
            if inside and not now:
                out += pending  # Comments above the next table belong to it.
            inside, pending = now, []
            if now and place is None:
                place = len(out)
        if not inside:
            out.append(line)
        elif line.strip() and not line.lstrip().startswith("#"):
            pending = []
        else:
            pending.append(line)
    if inside:
        out += pending
    if place is None:
        head = "".join(out)
        gap = "" if not head else newline if head.endswith("\n") else 2 * newline
        return head + gap + block, want
    return "".join(out[:place]) + block + "".join(out[place:]), want


def edited(client, text, server, *, preserve_role=False):
    """The new text, checked by reading it back. An entry that is right already changes nothing."""
    before = saved_entry(client, text)
    if preserve_role and before is not None:
        server = server_entry(server["env"]["PARALLAX_PROJECTS"], entry_role(before))
    keys, entry = (*client["keys"], NAME), client["entry"](server)
    is_toml = client.get("format") == "toml"
    new, want = (edit_toml if is_toml else edit_json)(text, keys, entry)
    try:
        got = tomllib.loads(new) if is_toml else parse(new)[0]
    except (ValueError, IndexError, RecursionError):
        got = None
    check(got == want, "its layout is unusual, so px cannot change it safely")
    after = lookup(want, keys)
    return (text if before == after else new), before, after


def current(path):
    try:
        info = path.stat()
    except FileNotFoundError:
        return None
    check(stat.S_ISREG(info.st_mode) and info.st_size <= 8 << 20, f"{path} is not a settings file.")
    return path.read_bytes()


def create(path, data, mode):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        os.fchmod(f.fileno(), mode)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def save(path, old, new, keep=True):
    """Keep a copy, then replace the file in one step."""
    mode, backup = 0o600, None
    if old is None:
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        mode = stat.S_IMODE(path.stat().st_mode)
    if old is not None and keep:
        backup = path.with_name(f"{path.name}.before-parallax-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}")
        create(backup, old, mode)
    staged = path.with_name(f".{path.name}.parallax-{secrets.token_hex(6)}")
    try:
        create(staged, new, mode)
        check(current(path) == old, f"{path} changed in the meantime. Nothing was written. Run the command again.")
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)
    return backup


def target(client, folder, config):
    if config:
        path = Path(os.path.abspath(config))
    else:
        base = Path(os.path.abspath(folder)) if folder else Path.home()
        names = client.get("folder" if folder else "home")
        if not names:
            other = "its own command above" if client.get("command") and not folder else "--config FILE"
            here = "" if folder or not client.get("folder") else ", or --folder DIR for one project folder"
            raise ValueError(f"px does not know a file of {client['name']} to change here. Use {other}{here}.")
        check(base.is_dir(), f"{base} is not a folder.")
        there = [base / n for n in names if (base / n).exists()]
        check(len(there) < 2, "Found " + " and ".join(map(str, there)) + ". Choose one with --config FILE.")
        path = there[0] if there else base / names[0]
    return path.resolve()  # A settings file is often a link into a folder of dotfiles. Change the file behind it.


def write(key, server, folder=None, config=None, yes=False, ask=None, *, preserve_role=False):
    client = CLIENTS[key]
    print(f"{client['name']}\n")
    if client.get("command") and not folder and not config:
        print("Its own command:\n\n  " + shlex.join(client["command"](server)) + "\n")
    if client.get("format") == "yaml":
        raise ValueError(f"{client['name']} keeps its settings in YAML, and px does not edit YAML. "
                         f"Paste the text from: {PX} {key}")
    path = target(client, folder, config)
    note = library_note(server)
    check(note is None, note)
    old = current(path)
    try:
        text = (old or b"").decode("utf-8")
        new, before, after = edited(client, text, server, preserve_role=preserve_role)
        env = (before or {}).get(client.get("env_field", "env"), {})
        managed = bool(MANAGED & env.keys())
        if managed:
            projects = server["env"]["PARALLAX_PROJECTS"]
            setup = shlex.join(["./start", "--agent", "--client", key, "--folder", projects])
            check(env.get("PARALLAX_CLIENT") == key and all(env.get(k) for k in MANAGED),
                  f"the saved setup is incomplete or for another client. Check the folder and run {setup}")
            check(env.get("PARALLAX_PROJECTS") == projects,
                  f"this entry belongs to another games folder. Set up the new folder with {setup}")
            previous, requested = entry_role(before), entry_role(after)
            check(requested != "lead" or previous == "lead",
                  "use a separate manual connection for a review lead. Keep this setup for editing or proposing")
    except ValueError as error:  # Includes bad UTF-8.
        raise ValueError(f"{path} was not changed: {error}. Check the settings and try again.") from error
    if old is not None and new == text:
        print(f"{path} already has this entry. Nothing to change.")
        return 0
    # Show only our own entry. The rest of the file may hold keys and tokens.
    if before is not None:
        print(f"This entry in {path}\n\n{snippet(client, before)}\n\nbecomes\n")
    else:
        print(f"This is added to {path}" + (", a new file" if old is None else "") + "\n")
    print(snippet(client, after) + "\n\nEverything else in the file stays as it is.")
    if not yes:
        interactive = ask or (sys.stdin.isatty() and sys.stdout.isatty())
        try:
            answer = (ask or input)("Write it? [y/N] ") if interactive else ""
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            print("Nothing was written." + ("" if interactive else " Add --yes to write it."))
            return 1
    backup = save(path, old, new.encode("utf-8"))
    print("Written." + (f" The file as it was: {backup}" if backup else ""))
    if managed and requested != previous:
        upgrade = " --allow-upgrade" if requested == "author" and previous == "worker" else ""
        print(f"Access changed. Before using this entry, confirm the new access with {setup} --role {requested}{upgrade}")
    else:
        print(f"Restart {client['name']} and ask it to call project_list.")
    return 0


def show(keys, server):
    for key in keys:
        client = CLIENTS[key]
        print(f"== {client['name']} ({key})")
        print(f"   {client['source']}")
        if client.get("note"):
            print("   " + client["note"])
        if client.get("command"):
            print("\nRun\n\n  " + shlex.join(client["command"](server)))
        places = ["~/" + n for n in client.get("home", ())[:1]] + [n + " in a project folder" for n in client.get("folder", ())[:1]]
        print(("\nOr put this in " if client.get("command") else "\nPut this in ") + " or ".join(places) + "\n"
              if places else "\nUse this\n")
        print(snippet(client, client["entry"](server)) + "\n")
    note = library_note(server)
    role = next(r for r in ("worker", "lead", "author") if ROLES[r].items() <= server["env"].items())
    if len(keys) > 1:
        print("Clients: " + ", ".join(keys))
        print(f"One of them:  {PX} codex")
        print(f"Set it up:    {PX} --write codex      (shows the change and asks first)")
        print(f"Try it:       {PX} --check")
    print(f"If a file already has that section, add only the entry named {NAME}. After moving Parallax, connect again: "
          "the entry holds full paths.")
    print({"author": "This connection may edit and export projects. Every edit can be undone. "
                     "For an agent that may only propose changes, add --role worker.",
           "worker": "This connection reads, tests and proposes changes. A person or a review lead approves them.",
           "lead": "This connection edits projects and approves the proposals of others."}[role])
    if note:
        print(note)
    return 0


# Trying it

class Client:
    """Just enough of a client to ask the server what works."""

    def __init__(self, server, **env):
        base = {k: os.environ[k] for k in PASSED if k in os.environ}
        self.errors = tempfile.TemporaryFile()
        try:
            self.process = subprocess.Popen([server["command"], *server["args"]], cwd="/", env={**base, **server["env"], **env},
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors)
        except OSError:
            self.errors.close()
            raise
        self.lines, self.count = queue.Queue(), 0
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.process.stdout:
            self.lines.put(line)
        self.lines.put(None)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.process.stdin.close()
        try:
            self.process.wait(5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.process.stdout.close()
        self.errors.close()

    def ask(self, method, params, timeout=20):
        self.count += 1
        try:
            self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.count, "method": method,
                                                 "params": params}).encode() + b"\n")
            self.process.stdin.flush()
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            raise ValueError(f"No answer within {timeout} seconds.") from None
        except OSError:
            line = None
        if line is None:
            self.errors.seek(0)
            last = self.errors.read().decode(errors="replace").strip().splitlines()[-1:]
            raise ValueError("The server stopped." + (" " + last[0][:300] if last else ""))
        reply = json.loads(line)
        check("result" in reply, reply.get("error", {}).get("message", "The server refused."))
        return reply["result"]

    def hello(self):
        self.ask("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                "clientInfo": {"name": "px-connect", "version": "1"}})
        self.process.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        return len(self.ask("tools/list", {})["tools"])

    def tool(self, name, timeout=SLOW, **arguments):
        result = self.ask("tools/call", {"name": name, "arguments": arguments}, timeout)
        check(not result.get("isError"), result["content"][0]["text"])
        return result["structuredContent"]


def desktop_needs():
    return [] if (ROOT / "bin/parallax").is_file() else [
        "a Parallax release with programs, or run make bin/parallax with the Blood compiler"]


def browser_needs():
    """What the browser preview cannot find, in words a person can act on."""
    if __package__:
        from . import web_inspect
    else:
        import web_inspect
    needs, node = [], shutil.which("node")
    version = ""
    if node:
        version = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
    numbers = [int(n) for n in re.findall(r"\d+", version)[:2]]
    if numbers < [22, 7]:
        needs.append("Node.js 22.7 or newer, which exporting a web page needs too" + (f" (this is {version})" if version else ""))
    chrome = os.environ.get("PARALLAX_CHROME") or next(filter(None, map(shutil.which, web_inspect.CHROMES)), None)
    if not chrome or not os.access(chrome, os.X_OK):
        needs.append("Chrome or Chromium. If it is installed, set PARALLAX_CHROME to its full path")
    if not needs:
        try:
            web_inspect.dependencies()
        except ValueError:
            needs.append("Playwright for Node.js: npm install -g playwright. If it is installed, set PARALLAX_PLAYWRIGHT "
                         "to the full path of its folder named playwright")
    return needs


def trial(server):
    """Yield (works, needed, title, words) for each part. The person's own library is only listed."""
    began = time.monotonic()
    try:
        with Client(server) as client:
            count = client.hello()
            yield True, True, "Server", f"starts in {time.monotonic() - began:.1f} s and offers {count} tools"
            note = library_note(server)
            try:
                check(note is None, note)
                listed = client.tool("project_list")
                found = f"{len(listed['projects'])}{' or more' if listed['more'] else ''}"
                yield True, True, "Project library", f"{found} projects in {server['env']['PARALLAX_PROJECTS']}"
            except ValueError as error:
                yield False, True, "Project library", str(error)
    except (ValueError, OSError) as error:
        yield False, True, "Server", str(error)
        return
    with tempfile.TemporaryDirectory(prefix="px-connect-") as scratch:
        # The parts are tried as an author, whatever the role: a worker shares them.
        library = str(Path(scratch).resolve())
        author = {**server, "env": {k: v for k, v in server["env"].items() if not any(k in r for r in ROLES.values())}}
        with Client(author, PARALLAX_PROJECTS=library) as client:
            client.hello()
            game = {}

            def attempt(title, words, needed, step, needs=()):
                if needs:
                    return False, needed, title, "install " + ", and ".join(needs)
                try:
                    if title != "Making games" and not game:
                        raise ValueError("needs the part above")
                    return True, needed, title, words(step())
                except (ValueError, OSError, subprocess.SubprocessError) as error:
                    return False, needed, title, str(error)

            def make():
                game.update(client.tool("project_create", project="Trial", template="game", include_image=False))
                return client.tool("project_playtest", project="Trial", styles=["expert"], seeds=1)

            def replay(host):
                return client.tool("project_replay", project="Trial", plan={"steps": [{"ticks": 60}]}, moments=["60"],
                                   host=host)

            yield attempt("Making games", lambda _: "a new game was made and played by the test player (bin/play)", True, make)
            yield attempt("Characters", lambda _: "a rigged character was made", False,
                          lambda: client.tool("project_character", project="Trial", character={"kind": "blob"},
                                              revision=client.tool("project_inspect", project="Trial")["revision"],
                                              include_image=False))
            yield attempt("Desktop player", lambda _: "drew a frame of that game off-screen", True,
                          lambda: replay("native"), desktop_needs())
            try:
                needs = browser_needs()
            except (OSError, subprocess.SubprocessError) as error:
                needs = [f"a working Node.js ({error})"]
            yield attempt("Browser preview", lambda _: "drew a frame of that game in Chrome", False,
                          lambda: replay("browser"), needs)


def report(server):
    """Print each part as it is tried. True if an agent can make games."""
    good, without = True, []
    for works, needed, title, words in trial(server):
        state = "works" if works else "missing" if needed else "optional"
        print(f"{state:9}{title:16} {words}", flush=True)
        good &= works or not needed
        without += [title.lower()] if state == "optional" else []
    if good and without:
        print(f"\nWithout the {' and the '.join(without)} everything else works.")
    return good


def try_it(server):
    print("Starting the server the way a client does.\n")
    good = report(server)
    print(f"\nEngine checked. Connect a client with {PX}" if good else
          "\nAn agent cannot make games here yet. Fix the first line marked missing.")
    return 0 if good else 1


def run(args):
    check(os.name == "posix", "Project tools need Linux or macOS for now.")
    for key in filter(None, (args.client, args.write)):
        check(key in CLIENTS, f"Unknown client {key}. px knows: " + ", ".join(CLIENTS))
    check(args.write or not (args.folder or args.config or args.yes), "--folder, --config and --yes belong to --write CLIENT.")
    check(sum(map(bool, (args.client, args.write, args.check))) <= 1, "Use one of CLIENT, --write CLIENT or --check.")
    server = server_entry(args.projects, args.role or "author")
    if args.check:
        return try_it(server)
    if args.write:
        return write(args.write, server, args.folder, args.config, args.yes, preserve_role=args.role is None)
    return show([args.client] if args.client else list(CLIENTS), server)
