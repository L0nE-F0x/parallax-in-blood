"""Words of a game in other languages: gettext files (PO, POT) and tables with a column for each language.

Runs in a process of its own, see intake.apart. It gives back plain rows. tools/word_tools.py finds their places in the game."""
import csv
import io
import json
from pathlib import Path
import re
import sys

LIMIT, ROWS = 8 << 20, 20000
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\", "a": "", "b": "", "f": "", "v": ""}


def text_of(raw, codes=("utf-8-sig",)):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        codes = ("utf-16",)
    for code in codes:
        try:
            text = raw.decode(code)
            break
        except (UnicodeError, LookupError):
            text = ""
    if not text.strip() or "\0" in text:
        raise ValueError("This file is empty or not a text in UTF-8. Save it again as UTF-8.")
    return text


def quoted(line, n):
    found = re.fullmatch(r'"((?:[^"\\]|\\.)*)"', line.strip())
    if not found:
        raise ValueError(f"Line {n} is damaged: a quotation mark is missing. Export the PO file again.")
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m[1], m[1]), found[1])


def gettext(raw):
    """(what the head says, rows of [context, original, translation, doubtful])."""
    said = re.search(rb"charset=([A-Za-z0-9_.:-]+)", raw[:20000])
    code = said[1].decode() if said and said[1] != b"CHARSET" else "utf-8"
    text = text_of(raw, ("utf-8-sig", code))
    rows, entry, word, doubtful, head = [], {}, None, False, {}

    def close():
        nonlocal entry, word, doubtful
        if "msgid" in entry:
            if "msgstr" not in entry:
                raise ValueError(f"The PO file is cut off after \"{entry['msgid'][:40]}\". Export it again.")
            if entry["msgid"] or "msgctxt" in entry:
                rows.append([entry.get("msgctxt", ""), entry["msgid"], entry["msgstr"], doubtful])
            else:
                head.update(line.split(":", 1) for line in entry["msgstr"].split("\n") if ":" in line)
        entry, word, doubtful = {}, None, False

    for n, line in enumerate(re.split(r"\r\n|\n|\r", text), 1):    # splitlines would also cut at rare characters inside a sentence.
        line = line.strip()
        if line.startswith("#"):
            if "msgstr" in entry:
                close()
            doubtful |= line.startswith("#,") and "fuzzy" in line
        elif line.startswith('"'):
            if word is None:
                raise ValueError(f"Line {n} is damaged: it belongs to no entry. Export the PO file again.")
            entry[word] += quoted(line, n)
        elif line:
            found = re.match(r"(msgctxt|msgid_plural|msgid|msgstr)(?:\[(\d)\])?\s+(.*)", line)
            if not found:
                raise ValueError(f"Line {n} is no line of a PO file. Export it again.")
            if found[1] in ("msgctxt", "msgid") and "msgstr" in entry:
                close()
            word = found[1] + (found[2] if found[2] and found[2] != "0" else "")
            entry[word] = quoted(found[3], n)
    close()
    return {k.strip().lower(): v.strip()[:200] for k, v in head.items()}, rows


def table(raw):
    text = text_of(raw, ("utf-8-sig", "cp1252")).lstrip("\r\n")
    first = text.partition("\n")[0]
    csv.field_size_limit(1 << 16)
    try:
        rows = [[c.strip() for c in row] for row in csv.reader(io.StringIO(text), delimiter=max(("\t", ";", ","), key=first.count), strict=True)]
    except csv.Error as error:
        raise ValueError(f"The table is damaged ({str(error)[:60]}). Save it again as CSV.") from None
    head = rows[0]
    for n, row in enumerate(rows[1:], 2):
        if any(row[len(head):]):
            raise ValueError(f"Line {n} has {len(row)} cells, and the first line names {len(head)} columns. Put words with a comma in quotation marks.")
    return head, [row + [""] * (len(head) - len(row)) for row in rows[1:] if any(row)]


def work(files, job):
    path = Path(files, job["name"])
    if path.stat().st_size > LIMIT:
        raise ValueError("The file is larger than 8 MiB. Split it.")
    if job["form"] == "po":
        head, rows = gettext(path.read_bytes())
    else:
        head, rows = table(path.read_bytes())
    if len(rows) > ROWS:
        raise ValueError(f"The file has more than {ROWS} entries. Split it.")
    return {"ok": True, "head": head, "rows": rows}


def main(home, files):
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))
        resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    except (ImportError, ValueError, OSError):
        pass
    try:
        said = work(files, json.loads(Path(home, "job.json").read_text()))
    except (ValueError, OSError) as error:
        said = {"ok": False, "reason": str(error)[:500]}
    except MemoryError:
        said = {"ok": False, "reason": "The file needs too much memory. Split it."}
    print(json.dumps(said))
    return 0 if said["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
