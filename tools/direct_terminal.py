"""Direct setup presentation. The launcher supplies facts, I/O and terminal capabilities."""

import math
import unicodedata


def _sun(size):
    """Sample the approved 48-unit Split Sun in 2 by 4 Braille dots per cell."""
    angle = math.radians(17)
    c, s = math.cos(angle), math.sin(angle)
    dots = ((1, 8), (2, 16), (4, 32), (64, 128))
    cells = [[0] * size for _ in range(size // 2)]
    for row in range(2 * size):
        for col in range(2 * size):
            x = (col + .5) * 24 / size - 24
            y = (row + .5) * 24 / size - 24
            a, b = x * c - y * s, x * s + y * c
            upper = b <= -2 and (a - 3) ** 2 + (b + 2) ** 2 <= 400
            lower = b >= 2 and (a + 3) ** 2 + (b - 2) ** 2 <= 400
            if upper or lower:
                cells[row // 4][col // 2] |= dots[row % 4][col % 2]
    return ["".join(chr(0x2800 + cell) if cell else " " for cell in line) for line in cells]


def _cells(char):
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1


def _wrap(text, width):
    """Soft-wrap at spaces. Preserve repeated spaces, paths and long unbroken names."""
    while text:
        used = 0
        space = 0
        for i, char in enumerate(text):
            used += _cells(char)
            if used > width:
                split = space if space >= width // 3 else i
                yield text[:split]
                text = text[split:]
                break
            if char == " ":
                space = i + 1
        else:
            yield text
            return


def render(stage: str, *, folder: str, clients: list[str], client: str = "",
           role: str = "", width: int = 80, color: bool = False,
           selected: int | None = None, plain: bool = False) -> str:
    """Return one stage with no input prompt or final newline. Focus is zero based."""
    styled = color and not plain
    width = max(12, width - 1)  # Leave the last terminal column free of autowrap.
    lines = []

    def safe(value):
        value = str(value)
        if not styled and not value.isascii():
            return ascii(value)
        return value if value.isprintable() and value.strip() == value else repr(value)

    def bold(text):
        return f"\033[1m{text}\033[0m" if styled else text

    def write(text, *, emphasis=False, prefix=""):
        for part in _wrap(text, width - len(prefix)):
            line = prefix + part
            lines.append(bold(line) if emphasis else line)
            prefix = " " * len(prefix)

    def field(label, value):
        if width >= 46:
            write(value, prefix=f"{label:<14}")
        else:
            write(label + "  " + value)

    def choice(i, title, note=""):
        active = i == selected
        prefix = f"{'>' if active else ' '} {i + 1}  "
        if note and width >= 68:
            write(f"{title:<17}{note}", prefix=prefix, emphasis=active)
        else:
            write(title, prefix=prefix, emphasis=active)
            if note:
                write(note, prefix=" " * len(prefix))

    name = safe(client) if client else "your agent"
    if stage == "choose":
        if styled and width >= 31:
            size = 10 if width >= 64 else 6
            header = [bold("Parallax in Blood"), "Agent setup"]
            for index, row in enumerate(_sun(size)):
                offset = index - (size // 2 - 2) // 2
                title = "  " + header[offset] if 0 <= offset < 2 else ""
                lines.append(f"\033[38;2;255;57;43m{row}\033[0m{title}")
        else:
            write("Parallax in Blood", emphasis=True)
        field("Games folder", safe(folder))
        lines.append("")
        write("Choose your agent", emphasis=True)
        for i, label in enumerate(clients):
            choice(i, safe(label))
    elif stage == "access":
        write("Allow access?", emphasis=True)
        field("Agent", name)
        field("Games folder", safe(folder))
        lines.append("")
        choice(0, "Edit games", "Create or change any game here.")
        choice(1, "Propose changes", "Review suggestions in Studio (F4).")
        choice(2, "Decline", "Stop without granting access.")
        lines.append("")
        write("Your agent handles trust and shell access separately.")
    elif stage == "confirm":
        write("Change access", emphasis=True)
        field("Agent", name)
        field("Games folder", safe(folder))
        lines.append("")
        write("Switch from proposals to direct edits for all games in this folder.")
        write("Choose No to keep proposals only.")
    elif stage == "waiting":
        write(f"Waiting for {name} to read the library.", emphasis=True)
        field("Games folder", safe(folder))
        if role:
            field("Access", {"author": "Edit games", "worker": "Propose changes"}[role])
        write("Review any folder or server trust request in your agent.")
    else:
        raise ValueError(f"Unknown terminal stage {stage!r}")
    return "\n".join(lines)
