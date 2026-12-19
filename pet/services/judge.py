"""Judging a learner's translation against a reference, for the say exercise and translation.

The model's own explanations proved unreliable when these prompts were measured, so callers show only its
corrected sentence.
"""
import difflib

from ..core.text import same, words

TO_ENGLISH = """You check an adult learner's English translation of a Chinese sentence.
You get the Chinese, a reference translation and the learner's answer. The reference is one good answer
among many: other wording, word order, contractions and synonyms are fine.
- problem_zh: in at most 20 Chinese characters, what is wrong with the answer; empty if nothing.
- verdict: "right" if it says what the Chinese says in correct English;
  "minor" if the meaning is right but there is a grammar or word-form mistake (tense, agreement, article,
  preposition, verb form);
  "wrong" if the meaning differs from the Chinese: something changed, missing or added.
- better: the learner's answer with only its mistakes fixed; for "right" repeat it, for "wrong" give the reference."""
TO_CHINESE = """You check an adult learner's Chinese translation of an English sentence.
You get the English, a reference translation and the learner's answer, which may come from speech recognition.
The reference is one good answer among many: other wording and word order are fine.
- problem_zh: in at most 20 Chinese characters, what is wrong with the answer; empty if nothing.
- verdict: "right" if it says what the English says; "minor" if the meaning is right but the Chinese is
  awkward; "wrong" if the meaning differs: something changed, missing or added.
- better: the learner's answer with only its mistakes fixed; for "right" repeat it, for "wrong" give the reference."""
INPUT = "{source_language}: {source}\nReference: {reference}\nLearner: {answer}"
SCHEMA = {"type": "object", "required": ["problem_zh", "verdict", "better"],
          "properties": {"problem_zh": {"type": "string"},
                         "verdict": {"type": "string", "enum": ["right", "minor", "wrong"]},
                         "better": {"type": "string"}}}


def judge(models, to_english, source, reference, answer):
    """('right', None), ('right', a better wording) or ('wrong', None)."""
    if to_english and same(reference, answer) or not to_english and plain(reference) == plain(answer):
        return "right", None
    a = models.ask(TO_ENGLISH if to_english else TO_CHINESE,
                   INPUT.format(source_language="Chinese" if to_english else "English", source=source,
                                reference=reference, answer=answer), SCHEMA)
    if a["verdict"] == "wrong":
        return "wrong", None
    better = a["better"].strip()
    unchanged = same(better, answer) if to_english else plain(better) == plain(answer)
    return "right", None if unchanged or not better else better


def plain(chinese):
    """Chinese without punctuation or spaces, to compare two answers."""
    return "".join(c for c in chinese if c.isalnum())


def changed_words(answer, better):
    """The words of `better` that are not in `answer`, by position, to mark them."""
    a, b = words(answer), better.split()
    keys = [" ".join(words(w)) for w in b]
    blocks = difflib.SequenceMatcher(None, a, keys, autojunk=False).get_opcodes()
    return {j for op, _, _, j1, j2 in blocks if op != "equal" for j in range(j1, j2)}
