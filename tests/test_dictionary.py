"""The dictionary format check (scripts/content/check.py) on a small dictionary built here."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "content"))
from check import check  # noqa: E402


def word(en, **changes):
    w = {"id": f"w:{en.lower()}", "kind": "word", "en": en, "pos": ["noun"], "forms": [], "function": False,
         "rank": 10, "ipa": "", "zh": "苹果", "senses": [{"pos": "n.", "zh": ["苹果"]}],
         "sentences": [{"en": f"I like the {en}.", "zh": "我喜欢它。", "gap": en, "tatoeba": [1, 2]}],
         "note": "", "status": "draft"}
    return {**w, **changes}


class Check(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "words").mkdir()
        (self.root / "decks").mkdir()
        self.words = {"a": [word("apple"), word("arm")], "b": [word("bag")]}
        self.decks = [{"id": "daily", "title": "日常", "shelf": "日常与专项", "note": "常用词"}]
        self.lists = {"daily": "apple\nbag\n"}

    def problems(self):
        for letter, ws in self.words.items():
            (self.root / "words" / f"{letter}.jsonl").write_text(
                "".join(json.dumps(w, ensure_ascii=False) + "\n" for w in ws), encoding="utf-8")
        (self.root / "decks.json").write_text(json.dumps(self.decks, ensure_ascii=False), encoding="utf-8")
        for deck, text in self.lists.items():
            (self.root / "decks" / f"{deck}.txt").write_text(text, encoding="utf-8")
        return check(self.root)

    def assertProblem(self, text):
        found = self.problems()
        self.assertTrue(any(text in p for p in found), found)

    def test_a_sound_dictionary_has_no_problems(self):
        self.assertEqual(self.problems(), [])

    def test_fields_are_checked(self):
        self.words["a"][0] = word("apple", zh="")
        self.words["a"][1] = word("arm", rank=0, extra=1)
        self.words["b"][0] = word("bag", senses=[{"pos": "n.", "zh": "包"}])
        found = self.problems()
        for text in ("a.jsonl:1: zh must be", "a.jsonl:2: unknown extra", "a.jsonl:2: rank must be",
                     "b.jsonl:1: senses must be"):
            self.assertTrue(any(text in p for p in found), (text, found))

    def test_a_rejected_word_may_lack_a_meaning_but_not_be_in_a_deck(self):
        self.words["b"][0] = word("bag", zh="", status="rejected")
        self.assertProblem("decks/daily.txt:2: 'bag' is not a word in words/, or is rejected")
        self.lists["daily"] = "apple\n"
        self.assertEqual(self.problems(), [])

    def test_sentences_are_checked(self):
        self.words["a"][0]["sentences"][0]["gap"] = "pear"
        self.words["a"][1]["sentences"][0]["tatoeba"] = ["1"]
        self.assertProblem("a.jsonl:1: sentence 1: gap 'pear' is not in its English")
        self.assertProblem("a.jsonl:2: sentence 1: tatoeba must be")

    def test_files_place_and_order(self):
        self.words["a"] = [word("arm"), word("apple"), word("bed")]
        found = self.problems()
        self.assertTrue(any("a.jsonl:2: 'apple' is out of order" in p for p in found), found)
        self.assertTrue(any("a.jsonl:3: belongs in words/b.jsonl" in p for p in found), found)

    def test_a_word_is_stored_once(self):
        self.words["b"].append(word("Bag", id="w:bag2"))
        self.assertProblem("b.jsonl:2: same en as words/b.jsonl:1")

    def test_broken_lines_are_named(self):
        self.problems()
        with open(self.root / "words" / "b.jsonl", "a", encoding="utf-8") as f:
            f.write("{not json\n")
        self.assertTrue(any(p.startswith("words/b.jsonl:2: not JSON") for p in check(self.root)))

    def test_decks_and_their_lists_match(self):
        self.lists["spare"] = "apple\n"
        self.decks.append({"id": "ielts", "title": "雅思", "shelf": "出国考试", "note": ""})
        found = self.problems()
        self.assertIn("decks/spare.txt: no deck 'spare' in decks.json", found)
        self.assertTrue(any("deck 2 must have non-empty" in p for p in found), found)
        self.decks[1]["note"] = "考试词"
        self.assertProblem("decks/ielts.txt: missing")

    def test_a_deck_lists_a_word_once(self):
        self.lists["daily"] = "apple\nApple\n"
        self.assertProblem("decks/daily.txt:2: 'Apple' is listed twice")


if __name__ == "__main__":
    unittest.main()
