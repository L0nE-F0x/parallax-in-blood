"""Fonts of a game: "font" in parallax.json, the files in fonts/, and what the exports take along.

"font" holds `sheet` for the desktop players, and `text` and `title` with the font file, its name and its licence notes.
Texts use `text`. Titles and numbers use `title`."""
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import zlib

if __package__:
    from . import intake
else:
    import intake

check = intake.check
USES = ("text", "title")
LIMIT, SHEET = 32 << 20, 5 << 20
FILE = r"fonts/[A-Za-z0-9_-]{1,80}_[0-9a-f]{16}\."
KINDS = {"ttf": "font/ttf", "otf": "font/otf", "woff": "font/woff"}


def listing(doc):
    """The entry of the manifest, checked. Empty for the built-in font."""
    own = doc.get("font")
    if own is None:
        return {}
    good = isinstance(own, dict) and isinstance(own.get("sheet"), str) and re.fullmatch(FILE + "font", own["sheet"])
    for use in USES if good else ():
        row = own.get(use)
        good = good and (row is None or isinstance(row, dict) and all(isinstance(row.get(k), str) for k in ("file", "name", "notes"))
                         and re.fullmatch(FILE + "(?:ttf|otf|woff)", row["file"]) and re.fullmatch(FILE + "txt", row["notes"]))
    check(good, 'The entry "font" in parallax.json is damaged. Import the font again with project_add_asset, or take the entry out for the built-in font.')
    return own


def files(doc):
    """{file: (ending, limit)} of everything that belongs to the font."""
    own = listing(doc)
    out = {own["sheet"]: (".font", SHEET)} if own else {}
    for use in USES:
        if own.get(use):
            out[own[use]["file"]] = Path(own[use]["file"]).suffix, LIMIT
            out[own[use]["notes"]] = ".txt", 1 << 20
    return out


def new_files(original, candidate):
    for file in files(candidate.doc):
        if not os.path.lexists(original.root / file) and os.path.lexists(candidate.root / file):
            yield file


def bring(root, dest, doc):
    """Copy the font of a project into a private copy."""
    try:
        wanted = files(doc)
    except ValueError:
        return      # project_check says so.
    for file in wanted:
        source = root / file
        if source.is_file() and not source.is_symlink() and not os.path.lexists(dest / file):
            (dest / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest / file)


def findings(root, doc):
    """What project_check says about the font."""
    try:
        wanted = files(doc)
        for file in wanted:
            check((root / file).is_file(), f"{Path(file).name} is missing in fonts/. Import the font again, or take \"font\" out of parallax.json for the built-in one.")
        if wanted:
            data = (root / doc["font"]["sheet"]).read_bytes()
            check(data[:4] == b"PXF1" and int.from_bytes(data[4:8], "little") == zlib.crc32(data[8:]), "The letters in fonts/ are damaged. Import the font again.")
    except (OSError, ValueError) as error:
        return {"issues": [{"code": "font_file", "message": str(error)}]}
    return {}


def read_fonts(sources):
    """(sheet, what is in the fonts, the unpacked files of WOFF2) for {use: path}. The reader runs in a process of its own."""
    with tempfile.TemporaryDirectory(prefix="px-font-") as folder:
        home = Path(folder)
        for use, path in sources.items():
            shutil.copyfile(path, home / use)
        (home / "job.json").write_text(json.dumps({"files": {use: use for use in sources}}))
        said = intake.apart("intake_font.py", home)
        return (home / "sheet.font").read_bytes(), said["fonts"], {use: (home / f"{use}.plain").read_bytes() for use in sources if (home / f"{use}.plain").is_file()}


def licences(folder, name):
    """Licence texts that lie beside the font, as Google Fonts and foundries pack them."""
    out = []
    for path in sorted((folder / name).parent.iterdir())[:500]:
        if path.is_file() and not path.is_symlink() and re.fullmatch(r"(?i)(?:.*[-_ ])?(?:ofl|licen[cs]e|copying|eula|fontlog)(?:[-_ ].*)?\.(?:txt|md)", path.name) and path.stat().st_size <= 128 << 10:
            out.append((path.name, path.read_text("utf-8", "replace")))
    return out[:4]


def add(pm, project, args, folder):
    """Bind a font of imports/ in the private copy, for texts, titles or both."""
    use = args.get("how", {}).get("use")
    uses = (use,) if use else USES
    path = folder / args["file"]
    raw = pm.read(path, LIMIT)
    digest = hashlib.sha256(raw).hexdigest()
    check(args.get("sha256", digest) == digest and args.get("source_hash", digest) == digest, f"{args['file']} changed since its hash was taken.")
    before = dict(listing(project.doc))
    sources = {u: path if u in uses else project.root / before[u]["file"] for u in USES if u in uses or before.get(u)}
    sheet, seen, plain = read_fonts(sources)
    raw = plain.get(uses[0], raw)        # Every browser and every tool here reads the unpacked font.
    own = seen[uses[0]]
    kind = {b"OTTO": "otf", b"wOFF": "woff"}.get(raw[:4], "ttf")
    check(raw[:4] != b"ttcf", "This is a collection of several fonts (TTC), and browsers do not open these. Take one TTF or OTF.")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(args["file"]).stem).strip("_-")[:60] or "Font"
    entry = {"file": f"fonts/{stem}_{digest[:16]}.{kind}", "name": own["name"], "notes": f"fonts/{stem}_{digest[:16]}.txt", "caps": own["caps"], "wide": own["wide"]}
    found = licences(folder, args["file"])
    notes = f"{own['name']}\n\n{own['notes']}\n" + "".join(f"\n---- {name} ----\n\n{text}\n" for name, text in found)
    font = {**before, **{u: entry for u in uses}, "sheet": f"fonts/letters_{hashlib.sha256(sheet).hexdigest()[:16]}.font"}
    (project.root / "fonts").mkdir(exist_ok=True)
    for file, data in ((entry["file"], raw), (entry["notes"], notes.encode()), (font["sheet"], sheet)):
        if not os.path.lexists(project.root / file):
            pm.write_new(project.root / file, data)
    (project.root / "parallax.json").write_bytes(pm.game_module().set_field(project.meta, json.loads(project.meta), "font", font))
    out = {"font": {"name": own["name"], "use": use or "text and title", "file": entry["file"], "notes": entry["notes"]}, "source_hash": digest}
    left = []
    if own["missing"]:
        left.append(f"The font has no {own['missing'][:60]}. These come from the built-in font.")
    if own["forbids"]:
        left.append("The font says that it must not be embedded in other files. Ask its maker, or take a font with an open licence, before you share this game.")
    elif not own["notes"] and not found:
        left.append("The font names no licence. Check that you may share it, and put its licence text beside it in imports/ to keep it with the game.")
    if left:
        out["left_out"] = left
    out["next"] = "Desktop and browser show it at once. See it with project_replay. Give how.use=title or how.use=text to use two fonts."
    return out


def shipped(doc):
    """What a desktop export takes: {file: (ending, limit)} without the font files, and the entry for its manifest."""
    return {file: row for file, row in files(doc).items() if row[0] in (".font", ".txt")}, {"sheet": listing(doc)["sheet"]} if listing(doc) else None


def web(root, doc, read, resource):
    """(CSS rules, function for the style sheet, notes) for the page of a game."""
    own = listing(doc)
    rules, texts, names = [], [], {}
    for use in USES:
        row = own.get(use)
        if row:
            kind = row["file"].rpartition(".")[2]
            address = resource(KINDS[kind], read(root / row["file"], LIMIT))
            names[use] = f"Game {use}"
            size = min(max(.7 / max(float(row.get("caps") or .7), .05), .7), 1.5)
            for style in ("normal", "italic"):      # The page has slanted numbers. A second drawing by the browser would only blur the font.
                rules.append(f'@font-face{{font-family:"{names[use]}";src:url({address});font-weight:100 900;font-style:{style};size-adjust:{size:.0%}}}')
            if use == "title":
                rules.append(f":root{{--wide:{max(float(row.get('wide') or .7) * size, .2):.3f}}}")
            texts.append(read(root / row["notes"], 1 << 20).decode("utf-8", "replace"))

    def style(css):
        if "title" in names:
            css = re.sub(r"(font:[^;{}]*?)(Anton,)", rf'\1"{names["title"]}",\2', css)
            css = re.sub(r"(font:italic 900[^;{}]*?)(Barlow)", rf'\1"{names["title"]}",\2', css)
        if "text" in names:
            css = re.sub(r"(font:(?!italic 900)[^;{}]*?)(Barlow)", rf'\1"{names["text"]}",\2', css)
        return "\n".join(rules) + ("\n" if rules else "") + css
    return style, "".join(f"<pre hidden>{html.escape(t)}</pre>" for t in dict.fromkeys(texts))
