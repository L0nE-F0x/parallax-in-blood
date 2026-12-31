"""Read the saved project revision and local setup hints for Studio's F2 panel.

The eight positions match Studio's client order. These are settings only.
A client must still read the intended library before reporting access.
"""
from pathlib import Path
import re
import sys

if __package__:
    from . import project_mcp as project
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import project_mcp as project


CLIENTS = ("claude-code", "codex", "gemini", "antigravity", "opencode", "cursor", "vscode", "windsurf")
UNKNOWN = "-" * len(CLIENTS)


def saved_revision(library, name):
    # existing() suggests alternatives for unknown names by scanning the library.
    # Studio has the exact key, so check just that directory with the same shared lock.
    if not re.fullmatch(project.NAME, name):
        return "-"
    try:
        root = library / name
        with project.lock(root):
            return project.Project(root).revision
    except (OSError, ValueError, RuntimeError, OverflowError):
        return "-"


def saved_roles(library):
    record = project._setup_record(library)
    clients = record.get("clients")
    if not isinstance(clients, dict):
        return UNKNOWN
    codes = []
    for key in CLIENTS:
        role = clients.get(key)
        code = "-"
        if role in ("author", "worker"):
            try:
                project.check_binding(library, role, key, record["library_id"], record.get("destination_id"))
                code = role[0]
            except (OSError, ValueError, RuntimeError, OverflowError):
                pass
        codes.append(code)
    return "".join(codes)


def context(args):
    if len(args) not in (1, 2):
        return "-", UNKNOWN
    try:
        library = project.library_path(args[0])
        revision = saved_revision(library, args[1]) if len(args) == 2 else "-"
        return revision, saved_roles(library)
    except (OSError, ValueError, RuntimeError, OverflowError):
        return "-", UNKNOWN


if __name__ == "__main__":
    try:
        revision, roles = context(sys.argv[1:])
    except Exception:
        # Keep the Studio protocol bounded even for unexpected parser failures.
        # Diagnostics can include private project paths and must not reach the UI.
        revision, roles = "-", UNKNOWN
    print(revision, roles)
