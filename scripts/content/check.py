"""Check that the dictionary keeps its format, so any tool or person may write it and the build can trust it.

Each problem names its file and line. build.py runs this first and builds nothing while a problem is left.
Run on its own: uv run python scripts/content/check.py
"""
import json
import sys
from pathlib import Path

DICTIONARY = Path(__file__).resolve().parents[2] / "dictionary"
STATUSES = ("draft", "confirmed", "rejected")
WORD_KEYS = {"id", "kind", "en", "pos", "forms", "function", "rank", "ipa", "zh", "senses", "sentences", "note",
             "status"}
DECK_KEYS = {"id", "title", "shelf", "note"}


def strings(value, empty=False):
    """A list of strings, none of them empty unless allowed."""
    return isinstance(value, list) and all(isinstance(v, str) and (empty or v.strip()) for v in value)


def word_problems(w, letter):
    """What is wrong with one word, as short phrases."""
    if not isinstance(w, dict):
        return ["not a JSON object"]
    out = []
    if missing := WORD_KEYS - w.keys():
        out.append(f"missing {', '.join(sorted(missing))}")
    if unknown := w.keys() - WORD_KEYS:
        out.append(f"unknown {', '.join(sorted(unknown))}")
    en = w.get("en")
    if not isinstance(en, str) or not en.strip() or en != en.strip():
        return out + ["en must be a non-empty string without outer spaces"]
    if en[0].lower() != letter:
        out.append(f"belongs in words/{en[0].lower()}.jsonl")
    if not isinstance(w.get("id"), str) or not w["id"].startswith(("w:", "s:")):
        out.append('id must start with "w:" or "s:"')
    if w.get("kind") not in ("word", "sentence"):
        out.append('kind must be "word" or "sentence"')
    if w.get("status") not in STATUSES:
        out.append(f"status must be one of {', '.join(STATUSES)}")
    if not isinstance(w.get("zh"), str) or (not w["zh"].strip() and w.get("status") != "rejected"):
        out.append("zh must be a non-empty string")
    for key in ("ipa", "note"):
        if not isinstance(w.get(key), str):
            out.append(f"{key} must be a string")
    for key in ("pos", "forms"):
        if not strings(w.get(key)):
            out.append(f"{key} must be a list of non-empty strings")
    if not isinstance(w.get("function"), bool):
        out.append("function must be true or false")
    if not isinstance(w.get("rank"), int) or isinstance(w.get("rank"), bool) or w["rank"] < 1:
        out.append("rank must be a whole number from 1")
    senses = w.get("senses")
    if not isinstance(senses, list) or not all(
            isinstance(s, dict) and s.keys() == {"pos", "zh"} and isinstance(s["pos"], str)
            and s["zh"] and strings(s["zh"]) for s in senses):
        out.append('senses must be a list of {"pos": text, "zh": [non-empty texts]}')
    sentences = w.get("sentences")
    if not isinstance(sentences, list):
        out.append("sentences must be a list")
        sentences = []
    for n, s in enumerate(sentences, 1):
        if not isinstance(s, dict) or not {"en", "zh", "gap"} <= s.keys() <= {"en", "zh", "gap", "tatoeba"} \
                or not all(isinstance(s[k], str) and s[k].strip() for k in ("en", "zh", "gap")):
            out.append(f'sentence {n} must be {{"en", "zh", "gap"}} texts, with "tatoeba" ids if from Tatoeba')
            continue
        if s["gap"] not in s["en"]:
            out.append(f"sentence {n}: gap {s['gap']!r} is not in its English")
        ids = s.get("tatoeba")
        if ids is not None and not (isinstance(ids, list) and 1 <= len(ids) <= 2
                                    and all(isinstance(i, int) and not isinstance(i, bool) and i > 0 for i in ids)):
            out.append(f"sentence {n}: tatoeba must be [English id] or [English id, Chinese id]")
    return out


def check(root=DICTIONARY):
    """Every problem in the dictionary at root, as "path:line: problem"; empty when it is sound."""
    problems = []
    seen_id, seen_en, live = {}, {}, set()
    words = root / "words"
    for path in sorted(words.glob("*.jsonl")):
        rel = path.relative_to(root)
        if len(path.stem) != 1 or not path.stem.isalpha() or not path.stem.islower():
            problems.append(f"{rel}: a words file is named by one lowercase letter")
        last = ""
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                problems.append(f"{rel}:{n}: empty line")
                continue
            try:
                w = json.loads(line)
            except ValueError as err:
                problems.append(f"{rel}:{n}: not JSON ({err})")
                continue
            problems += [f"{rel}:{n}: {p}" for p in word_problems(w, path.stem)]
            if not isinstance(w, dict) or not isinstance(w.get("en"), str) or not w["en"].strip():
                continue
            en = w["en"].lower()
            if en < last:
                problems.append(f"{rel}:{n}: {w['en']!r} is out of order (sorted by lowercase en)")
            last = en
            for key, seen, what in ((w.get("id"), seen_id, "id"), (en, seen_en, "en")):
                if key in seen:
                    problems.append(f"{rel}:{n}: same {what} as {seen[key]}")
                seen[key] = f"{rel}:{n}"
            if w.get("status") != "rejected":
                live.add(en)

    try:
        decks = json.loads((root / "decks.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        return problems + [f"decks.json: cannot be read ({err})"]
    if not isinstance(decks, list):
        return problems + ["decks.json: must be a list of decks"]
    ids = []
    for n, d in enumerate(decks, 1):
        if not isinstance(d, dict) or d.keys() != DECK_KEYS or not all(
                isinstance(d[k], str) and d[k].strip() for k in DECK_KEYS):
            problems.append(f"decks.json: deck {n} must have non-empty {', '.join(sorted(DECK_KEYS))}")
            continue
        if d["id"] in ids:
            problems.append(f"decks.json: deck id {d['id']!r} is used twice")
        ids.append(d["id"])
    for path in sorted((root / "decks").glob("*.txt")):
        if path.stem not in ids:
            problems.append(f"{path.relative_to(root)}: no deck {path.stem!r} in decks.json")
    for deck in ids:
        path = root / "decks" / f"{deck}.txt"
        rel = path.relative_to(root)
        if not path.exists():
            problems.append(f"{rel}: missing, decks.json lists the deck")
            continue
        listed = set()
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            en = line.strip().lower()
            if not en or line != line.strip():
                problems.append(f"{rel}:{n}: one word per line, without spaces around it")
            elif en in listed:
                problems.append(f"{rel}:{n}: {line.strip()!r} is listed twice")
            elif en not in live:
                problems.append(f"{rel}:{n}: {line.strip()!r} is not a word in words/, or is rejected")
            listed.add(en)
    return problems


def report(problems, most=50):
    """Print the problems, at most `most` of them; True when there were any."""
    for p in problems[:most]:
        print(p, file=sys.stderr)
    if len(problems) > most:
        print(f"... and {len(problems) - most} more", file=sys.stderr)
    return bool(problems)


if __name__ == "__main__":
    found = check()
    if report(found):
        raise SystemExit(f"{len(found)} problems in the dictionary")
    print("dictionary ok")
