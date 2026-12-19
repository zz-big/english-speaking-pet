"""A person checks the dictionary's draft words, one card at a time, and the dictionary keeps the decision.

Keys: Enter confirms, e edits the card in $EDITOR, n writes a tip, x drops the word, s skips, q quits.
Confirming sets the word's status to "confirmed", dropping to "rejected" (the build leaves it out); each decision
is written to the dictionary (dictionary/words/) at once, so review can stop and resume anywhere.
Run: uv run python scripts/content/review.py [--deck ielts] [--word agree]
Draft words come the most common first. Rebuild the library afterwards: uv run python scripts/content/build.py
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pet.cli import screens, ui  # noqa: E402
from pet.texts import Review  # noqa: E402
from build import decks, load, save  # noqa: E402
from check import word_problems  # noqa: E402

EDITABLE = ("zh", "senses", "sentences", "note")  # what a person may change on a card


def edit(w):
    """Open the editable fields as JSON in $EDITOR; the changed fields, or None when the result breaks the format.
    A Tatoeba sentence whose English was changed is no longer Tatoeba's, so it loses its ids."""
    with tempfile.NamedTemporaryFile("w+", suffix=".json", encoding="utf-8", delete=False) as f:
        json.dump({k: w.get(k) for k in EDITABLE}, f, ensure_ascii=False, indent=2)
        path = f.name
    try:
        subprocess.run([*os.environ.get("EDITOR", "vi").split(), path], check=True)
        changed = json.loads(Path(path).read_text(encoding="utf-8"))
        changed = {k: changed[k] for k in EDITABLE if isinstance(changed, dict) and k in changed}
        original = {tuple(s["tatoeba"]): s["en"] for s in w["sentences"] if "tatoeba" in s}
        for s in changed.get("sentences", []):
            if isinstance(s, dict) and "tatoeba" in s and original.get(tuple(s["tatoeba"])) != s.get("en"):
                del s["tatoeba"]
        if problems := word_problems({**w, **changed}, w["en"][0].lower()):
            raise ValueError("; ".join(problems))
        return changed
    except (subprocess.CalledProcessError, ValueError, TypeError) as err:
        ui.bad(Review.not_saved.format(error=err))
        ui.key()
        return None
    finally:
        os.unlink(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck")
    ap.add_argument("--word")
    args = ap.parse_args()
    words = load()
    deck = {en.lower() for d in decks() if d["id"] == args.deck for en in d["words"]}
    if args.deck and not deck:
        raise SystemExit(f"no deck {args.deck}")
    todo = [w for w in words if w.get("status", "draft") == "draft" and not w.get("function")
            and (not args.deck or w["en"].lower() in deck) and (not args.word or w["en"] == args.word)]
    todo.sort(key=lambda w: w.get("rank", 999999))
    done = 0
    try:
        for n, w in enumerate(todo):
            while True:
                ui.draw(screens.review_card(w, len(todo) - n))
                k = ui.key(echo=False)
                if k == "e":
                    if changed := edit(w):
                        w.update(changed)
                    continue
                if k == "n":
                    w["note"] = ui.line(Review.ask_note)
                    continue
                if k in ("enter", "x"):
                    w["status"] = "confirmed" if k == "enter" else "rejected"
                    save(words)
                    done += 1
                if k == "q":
                    return
                if k in ("enter", "x", "s"):
                    break
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        checked = sum(w.get("status") in ("confirmed", "rejected") for w in words)
        ui.show("", Review.done.format(reviewed=checked, total=len(words)))


if __name__ == "__main__":
    main()
