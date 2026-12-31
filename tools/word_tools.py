"""Translations of imports/ as the second language of a level: project_add_asset with a PO file or a table of words.

An entry finds its place by the original text, or by the name of the place such as goal or 6. Texts are not part of the
rules, so replays, saves and digests stay as they are."""
import csv
import hashlib
import json
from pathlib import Path
import re
import tempfile
import unicodedata

if __package__:
    from . import game_scene, intake, map_tools, project_mcp as pm
else:
    import game_scene
    import intake
    import map_tools
    import project_mcp as pm

check = pm.check
LIMIT, NAME = 8 << 20, 2 * game_scene.TEXT_SET - 1
KEYS = {"key", "keys", "text", "texts", "source", "original", "msgid", "string", "strings", "words", "word"}
# The names of languages in the letters that both players draw.
LANGUAGES = {"en": "English", "id": "Indonesia", "ms": "Melayu", "jv": "Jawa", "su": "Sunda", "tl": "Tagalog", "de": "Deutsch", "fr": "Francais", "es": "Espanol", "pt": "Portugues",
             "it": "Italiano", "nl": "Nederlands", "sv": "Svenska", "da": "Dansk", "nb": "Norsk", "no": "Norsk", "fi": "Suomi", "is": "Islenska", "pl": "Polski", "cs": "Cestina", "sk": "Slovencina",
             "sl": "Slovenscina", "hr": "Hrvatski", "hu": "Magyar", "ro": "Romana", "tr": "Turkce", "ca": "Catala", "eu": "Euskara", "gl": "Galego", "et": "Eesti", "lv": "Latviesu",
             "lt": "Lietuviu", "sq": "Shqip", "sw": "Kiswahili", "af": "Afrikaans", "cy": "Cymraeg", "ga": "Gaeilge", "eo": "Esperanto", "la": "Latina"}
OTHERS = {"ru", "uk", "bg", "sr", "el", "ar", "he", "fa", "ur", "hi", "bn", "ta", "te", "th", "km", "lo", "my", "ka", "hy", "ko", "ja", "zh", "vi"}
IN_ENGLISH = {"indonesian": "id", "malay": "ms", "german": "de", "french": "fr", "spanish": "es", "portuguese": "pt", "italian": "it", "dutch": "nl", "swedish": "sv", "danish": "da", "norwegian": "nb",
              "finnish": "fi", "polish": "pl", "czech": "cs", "hungarian": "hu", "romanian": "ro", "turkish": "tr", "bahasa indonesia": "id"}
PLAIN = str.maketrans({"ß": "ss", "ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "ð": "d", "Ð": "D", "þ": "th", "Þ": "Th", "ı": "i",
                       "“": '"', "”": '"', "„": '"', "«": '"', "»": '"', "‘": "'", "’": "'", "‚": "'", "‹": "'", "›": "'", "–": "-", "—": "-", "−": "-", "‐": "-", "‑": "-", "…": "...",
                       "¿": "", "¡": "", "\u00ad": "", "\u200b": "", "·": "-", "•": "-", "×": "x", "~": "-"})
GERMAN = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"})


def language(word):
    """(code, name) of what a column or a head says, such as de_DE, English (en) or Deutsch. ("", "") if it is none."""
    word = word.strip()
    inside = re.search(r"\(([A-Za-z]{2})(?:[-_@].*)?\)$", word)
    code = (inside[1] if inside else word if re.fullmatch(r"[A-Za-z]{2}(?:[-_@][A-Za-z@_-]{2,12})?", word) else "")[:2].lower()
    plain = drawn(word)[0].lower()
    code = code if code in LANGUAGES or code in OTHERS else IN_ENGLISH.get(plain) or next((k for k, v in LANGUAGES.items() if v.lower() == plain), "")
    return code, LANGUAGES.get(code, "")


def drawn(text, code=""):
    """(the text in the letters of both players or None, whether a letter lost its accent)."""
    text = " ".join(text.split())
    if text.isascii() and "~" not in text:
        return text if text.isprintable() else None, False
    plain = unicodedata.normalize("NFC", text).translate(GERMAN if code == "de" else {}).translate(PLAIN)
    plain = "".join(c for c in unicodedata.normalize("NFKD", plain) if not unicodedata.combining(c))
    return " ".join(plain.split()) if plain.isascii() and plain.isprintable() else None, True


def is_table(folder, name, how):
    """Whether a CSV file holds words and no placements: its first line names a key or languages, and no place."""
    try:
        first = pm.read(folder / name, map_tools.LIMIT)[:8192]
        text = first.decode("utf-16" if first[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", "replace").lstrip("\r\n").partition("\n")[0]
        head = [c.strip().lower() for c in next(csv.reader([text], delimiter=max(("\t", ";", ","), key=text.count)))]
    except (OSError, ValueError, StopIteration, csv.Error):
        return False
    if len(head) < 2 or {"x", "z", "model", "kind", "class", "type", "slot"} & set(head):
        return False
    return "language" in how or head[0] in KEYS or sum(bool(language(c)[0]) for c in head) > 1


def menu_defaults():
    """The English words of the menus, in the order of their slots."""
    source = (pm.game_scene.SDK / "play/menu_words.blood").read_text()
    words = re.findall(r'"([^"]*)"', re.search(r"MENU_DEFAULTS:\[str;\d+\] = \[(.*?)\]\n", source, re.S)[1])
    check(len(words) == game_scene.MENU_WORDS, "The words of the menus are missing in this kit.")
    return words


def places(game):
    """({slot: original}, {name: slot}) of everything that has a translation."""
    own = {i: game.texts[i] for i in range(game_scene.TEXT_SET - 1) if game.texts.get(i)}
    first = game_scene.MENU_TEXT
    own |= {first + 2 * n: game.texts.get(first + 2 * n) or word for n, word in enumerate(menu_defaults())}
    names = {str(i): i for i in (*range(game_scene.TEXT_SET - 1), *range(first, game_scene.TEXTS, 2))}
    names |= {f"message {i}": i for i in range(6, 32)}
    for i in (*range(6), *range(32, game_scene.TEXT_SET - 1), *range(first, game_scene.TEXTS, 2)):
        names.setdefault(game_scene.text_name(i).replace("_", " "), i)
    return own, names


def target(slot):
    return slot + (game_scene.TEXT_SET if slot < game_scene.TEXT_SET else 1)


def key(text):
    return " ".join(str(text).split())


def listed(things, most=6):
    return ", ".join(things[:most]) + (f" and {len(things) - most} more" if len(things) > most else "")


def having(count):
    return f"{count} translation{' has' if count == 1 else 's have'}"


def columns(said, how, own, names):
    """(rows of [place, original, translation, doubtful], the two names of languages) of a table."""
    head, rows = said["head"], said["rows"]
    slots = lambda cell: names.get(key(cell).lower().replace("_", " "))    # noqa: E731
    originals = {key(v) for v in own.values()}
    tongues = [n for n, title in enumerate(head) if title and (n or title.lower() not in KEYS)]
    if len(tongues) == len(head) and not language(head[0])[0] and len(head) > 2:
        tongues = tongues[1:]
    wanted = how.get("language")
    if wanted:
        same = [n for n in tongues if head[n].lower() == wanted.lower() or language(head[n])[0] and language(head[n])[0] == language(wanted)[0]]
        check(same, f"The table has no column for {wanted}. It has {listed([head[n] for n in tongues], 20)}.")
    fits = {n: sum(key(row[n]) in originals for row in rows) for n in range(len(head))}
    rest = [n for n in tongues if not wanted or n != same[0]]
    first = max(rest, key=lambda n: (fits[n], -n)) if rest else 0
    if not wanted:
        same = [n for n in tongues if n != first]
        check(same, "The table needs two columns with words: the original and a translation.")
        check(len(same) == 1, f"The table has {len(same)} translations: {listed([head[n] for n in same], 20)}. A level holds one beside the original. Choose it, for example how={json.dumps({'language': head[same[0]]})}.")
    column = same[0]
    out = [[slots(row[0]) if first != 0 and column != 0 else None, row[first] if fits[first] or first else row[0], row[column], False] for row in rows]
    return out, head[first] if first in tongues else "", head[column]


def add(project, args, folder, form):
    how, name = args.get("how", {}), args["file"]
    check("slot" not in args and how.keys() <= {"language"}, "A translation takes no slot, and of how only language.")
    game = project.scene.game
    check(game, "Only a game has words to translate. Make it one with project_make_game first.")
    raw = pm.read(folder / name, LIMIT)
    digest = hashlib.sha256(raw).hexdigest()
    check(args.get("sha256", digest) == digest and args.get("source_hash", digest) == digest, f"{name} changed since its hash was taken.")
    with tempfile.TemporaryDirectory(prefix="px-words-") as home:
        Path(home, "job.json").write_text(json.dumps({"name": name, "form": form}))
        said = intake.apart("intake_words.py", home, folder)
    own, names = places(game)
    if form == "po":
        rows = [[names.get(key(ctx).lower().replace("_", " ")), old, new, doubt] for ctx, old, new, doubt in said["rows"]]
        source, tongue = "", how.get("language") or said["head"].get("language", "")
    else:
        rows, source, tongue = columns(said, how, own, names)
    code, title = language(tongue)
    title = title or (drawn(tongue)[0] or "")[:16].strip()
    check(any(row[2] for row in rows), f"{name} has no translations yet. Fill it in first.")
    by_text, by_case = {}, {}
    for slot, text in own.items():
        by_text.setdefault(key(text), []).append(slot)
        by_case.setdefault(key(text).lower(), []).append(slot)
    limit = game_scene.tables().text_limit
    words, originals, strange, long, marks, doubtful, foreign, accents, done = {}, {}, 0, [], [], 0, 0, 0, set()
    for place, old, new, doubt in rows:
        slots = [place] if place is not None else by_text.get(key(old)) or by_case.get(key(old).lower(), [])
        if not slots:
            strange += 1
            continue
        if doubt or not new:
            doubtful += doubt
            continue
        plain, lost = drawn(new, code)
        if plain is None:
            foreign += 1
            continue
        for slot in slots:
            if place is not None and old and key(old) != key(own.get(slot, "")) and form != "po":
                fresh = drawn(old)[0]
                if fresh and len(fresh) <= limit(slot):
                    originals[slot] = own[slot] = fresh
            what = f"{game_scene.text_name(slot)} {slot}"
            if len(plain) > limit(slot):
                long.append(f"{what} ({len(plain)} of {limit(slot)} letters)")
            elif slot in own and own[slot].count("#") != plain.count("#") or slot in own and bool(re.search(r"\[[A-D]>=", own[slot])) != bool(re.search(r"\[[A-D]>=", plain)):
                marks.append(what)
            else:
                words[slot] = plain
                accents += lost
    if not words and foreign:
        raise ValueError(f"{having(foreign)} letters that the players cannot draw yet. They draw the Latin letters of English.")
    here = [drawn(own[s])[0] for s in list(own)[:3]]
    check(words, f"No entry of {name} fits a text of this level. An entry needs the original word for word, such as \"{here[0]}\", or the name of its place, such as goal or 6." if not long and not marks else
          "No translation fits. " + (f"Too long: {listed(long)}. " if long else "") + (f"Without the same # or [A>=1?..|..] as the original: {listed(marks)}." if marks else ""))
    operations = [({"op": "text", "index": slot, "value": text}, f"Text {slot}") for slot, text in originals.items()]
    operations += [({"op": "text", "index": target(slot), "value": text}, f"Text {target(slot)}") for slot, text in sorted(words.items()) if game.texts.get(target(slot)) != text]
    change = len(operations) - len(originals)
    if title and game.texts.get(NAME) != title and (how.get("language") or not game.texts.get(NAME) or change):
        operations.append(({"op": "text", "index": NAME, "value": title}, "The name of the language"))
    first_name = language(source)[1]
    if first_name and not game.texts.get(game_scene.TEXT_SET - 1):
        operations.append(({"op": "text", "index": game_scene.TEXT_SET - 1, "value": first_name}, "The name of the language"))
    check(operations, "Nothing changed: the game has all these words already.")
    out = map_tools.finish(project, operations, [], {}, {})
    texts = project.scene.game.texts
    missing = [f"{game_scene.text_name(s)} {s}" for s in own if not texts.get(target(s))]
    report = {"words": {"written": change, "same": len(words) - change, "originals_changed": len(originals), "language": texts.get(NAME, ""), "still_original": len(missing)}, **out, "source_hash": digest}
    if missing:
        report["still_original"] = missing[:40]
    by = re.sub(r"\s*<[^>]*>|\S+@\S+", "", said["head"].get("last-translator", "")).strip() if form == "po" else ""
    if by and by.upper() != "FULL NAME":
        report["translated_by"] = drawn(by)[0] or by
    left = []
    if long:
        left.append(f"Too long for their place, so the original stays: {listed(long)}.")
    if marks:
        left.append(f"Without the same # or [A>=1?..|..] as the original, so the original stays: {listed(marks)}.")
    if doubtful:
        left.append(f"{doubtful} {'entry is' if doubtful == 1 else 'entries are'} marked fuzzy. Check them in the PO editor, then import again.")
    if foreign:
        left.append(f"{having(foreign)} letters that the players cannot draw yet.")
    if accents:
        left.append(f"{accents} translation{' lost its' if accents == 1 else 's lost their'} accents, because both players draw plain Latin letters.")
    if strange:
        left.append(f"{strange} {'entry fits' if strange == 1 else 'entries fit'} no text of this level.")
    if left:
        report["left_out"] = left
    if not texts.get(NAME):
        report["next"] = 'Name the language: {"op": "text", "index": 49, "alternate": true, "value": "Indonesia"}.'
    elif not texts.get(game_scene.TEXT_SET - 1):
        report["next"] = 'Name the original language too: {"op": "text", "index": 49, "value": "English"}. The title and pause screens switch between both.'
    else:
        report["next"] = "The title and pause screens switch between both languages. Import the file again after a change: only what changed there changes here."
    return report
