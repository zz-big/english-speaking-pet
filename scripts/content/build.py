"""Build data/content.db, the app's read-only word library, from the dictionary in dictionary/.

The dictionary is the project's own and has three parts:
- words/<letter>.jsonl: every word once, one per line, in the file of its first letter, sorted;
- decks/<deck>.txt: the words of one deck, one per line, as written in the word's "en";
- decks.json: each deck's id, title, shelf and note, in the order the app lists them.
check.py runs first: while the dictionary breaks its format, nothing is built. A rejected word is left out.
Entry ids stay "w:<word>", so learning records survive every rebuild.
Run: uv run python scripts/content/build.py
"""
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pet.adapters.sql import CONTENT_SCHEMA  # noqa: E402
from check import check, report  # noqa: E402

DICTIONARY = ROOT / "dictionary"
WORDS = DICTIONARY / "words"
DECKS = DICTIONARY / "decks"
OUT = ROOT / "data" / "content.db"
JOIN = "\uff1b"  # the full-width semicolon between the Chinese words of one meaning


def load():
    """The dictionary's words, file by file."""
    words = []
    for path in sorted(WORDS.glob("*.jsonl")):
        with open(path, encoding="utf-8") as f:
            words += [json.loads(line) for line in f if line.strip()]
    return words


def save(words):
    """Write the words back, each in the file of its first letter, sorted, so a change shows up as a small diff."""
    files = {}
    for w in words:
        files.setdefault(w["en"][0].lower(), []).append(w)
    for letter, group in files.items():
        group.sort(key=lambda w: w["en"].lower())
        path = WORDS / f"{letter}.jsonl"
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(w, ensure_ascii=False) + "\n" for w in group)
        tmp.replace(path)


def decks():
    """Each deck in order, with the words its list names."""
    out = json.loads((DICTIONARY / "decks.json").read_text(encoding="utf-8"))
    for d in out:
        path = DECKS / f"{d['id']}.txt"
        d["words"] = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return out


def main():
    if report(problems := check(DICTIONARY)):
        raise SystemExit(f"{len(problems)} problems in the dictionary: nothing built")
    shelves = decks()
    OUT.parent.mkdir(exist_ok=True)  # data/ is local only: a fresh checkout has none
    tmp = OUT.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(CONTENT_SCHEMA)
    db.executemany("INSERT INTO deck (id, title, rank, note, shelf) VALUES (:id, :title, :rank, :note, :shelf)",
                   [{**d, "rank": n} for n, d in enumerate(shelves)])
    left_out = 0
    ids = {}
    for w in load():
        if w["status"] == "rejected":
            left_out += 1
            continue
        db.execute("INSERT INTO entry (id, kind, en, zh, ipa, note, forms, rank, reviewed)"
                   " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (w["id"], w["kind"], w["en"], w["zh"], w["ipa"], w["note"], "|".join(w["forms"]), w["rank"],
                    int(w["status"] == "confirmed")))
        db.executemany("INSERT INTO sense VALUES (?, ?, ?, ?)",
                       [(w["id"], n, s["pos"], JOIN.join(s["zh"])) for n, s in enumerate(w["senses"])])
        db.executemany("INSERT INTO example VALUES (?, ?, ?, ?, ?)",
                       [(w["id"], n, s["en"], s["zh"], s["gap"]) for n, s in enumerate(w["sentences"])])
        ids[w["en"].lower()] = w["id"]
    for d in shelves:
        in_it = {ids[en.lower()] for en in d["words"]}
        db.executemany("INSERT INTO deck_entry VALUES (?, ?)", [(d["id"], i) for i in sorted(in_it)])
    db.commit()
    counts = db.execute("SELECT d.title, COUNT(*),"
                        " TOTAL(NOT EXISTS (SELECT 1 FROM example x WHERE x.entry_id = de.entry_id))"
                        " FROM deck d JOIN deck_entry de ON de.deck_id = d.id GROUP BY d.id ORDER BY d.rank").fetchall()
    total, alone = db.execute("SELECT COUNT(*), TOTAL(NOT EXISTS (SELECT 1 FROM example x WHERE x.entry_id = e.id))"
                              " FROM entry e").fetchone()
    db.close()
    tmp.replace(OUT)
    for title, n, without in counts:
        print(f"{title}: {n} words, {int(without)} without a sentence")
    print(f"entries: {total}, {int(alone)} without a sentence; left out: {left_out}")


if __name__ == "__main__":
    main()
