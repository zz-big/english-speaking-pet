"""The model's own explanations proved unreliable when these prompts were measured, so callers show
only its corrected sentence."""
import difflib
from enum import StrEnum

from ..core.rules import Judged, Task
from ..core.text import same, words
from .runtime import Runner



class Mark(StrEnum):
    """What the model says of an answer, as the prompts name it."""
    RIGHT = "right"
    MINOR = "minor"
    WRONG = "wrong"


JUDGE_TO_EN_PROMPT = """You check an adult learner's English translation of a Chinese sentence.
You get the Chinese, a reference translation and the learner's answer. The reference is one good answer
among many. Judge the learner directly against the Chinese. Accept idiomatic paraphrases, contractions,
word order changes and equivalent ways of expressing time. Chinese often leaves number and tense implicit.
A different choice of singular or plural, simple past or present perfect is fine when the facts are the same.
A minor error must be ungrammatical in ordinary English. A grammatical paraphrase earns "right" even if you
prefer the reference. For example, moving an event to a later date and postponing it mean the same thing.
Only report a mistake if you can identify a specific grammar error or a changed fact.
- problem_zh: in at most 20 Chinese characters, what is wrong with the answer; empty if nothing.
- verdict: "right" if it says what the Chinese says in correct English;
  "minor" if the meaning is right but there is a grammar or word-form mistake (tense, agreement, article,
  preposition, verb form);
  "wrong" if the meaning differs from the Chinese: something changed, missing or added.
- better: the learner's answer with only its mistakes fixed; for "right" repeat it, for "wrong" give the reference.
Only compare the learner to the Chinese. Never rewrite a correct answer to match the reference."""
JUDGE_TO_ZH_PROMPT = """You check an adult learner's Chinese translation of an English sentence.
You get the English, a reference translation and the learner's answer, which may come from speech recognition.
The reference is one good answer among many: other wording and word order are fine.
- problem_zh: in at most 20 Chinese characters, what is wrong with the answer; empty if nothing.
- verdict: "right" if it says what the English says; "minor" if the meaning is right but the Chinese is
  awkward; "wrong" if the meaning differs: something changed, missing or added.
- better: the learner's answer with only its mistakes fixed; for "right" repeat it, for "wrong" give the reference."""
JUDGE_INPUT = "{source_language}: {source}\nReference: {reference}\nLearner: {answer}"
JUDGE_SCHEMA = {"type": "object", "required": ["problem_zh", "verdict", "better"],
                "properties": {"problem_zh": {"type": "string"},
                               "verdict": {"type": "string", "enum": list(Mark)},
                               "better": {"type": "string"}}}


def judge(run: Runner, to_english, source, reference, answer):
    if to_english and same(reference, answer) or not to_english and plain(reference) == plain(answer):
        return Judged.RIGHT, None
    a = run.ask(Task.JUDGE_TO_EN if to_english else Task.JUDGE_TO_ZH,
                JUDGE_TO_EN_PROMPT if to_english else JUDGE_TO_ZH_PROMPT,
                JUDGE_INPUT.format(source_language="Chinese" if to_english else "English", source=source,
                                   reference=reference, answer=answer), JUDGE_SCHEMA)
    if a["verdict"] == Mark.WRONG:
        return Judged.WRONG, None
    if a["verdict"] == Mark.RIGHT:
        return Judged.RIGHT, None
    better = a["better"].strip()
    unchanged = same(better, answer) if to_english else plain(better) == plain(answer)
    return Judged.RIGHT, None if unchanged or not better else better


def plain(chinese):
    return "".join(c for c in chinese if c.isalnum())


def changed_words(answer, better):
    a, b = words(answer), better.split()
    keys = [" ".join(words(w)) for w in b]
    blocks = difflib.SequenceMatcher(None, a, keys, autojunk=False).get_opcodes()
    return {j for op, _, _, j1, j2 in blocks if op != "equal" for j in range(j1, j2)}
