import difflib
from dataclasses import dataclass

from ...core.ports import ModelError
from ...core.rules import Judged, Skill, Step
from ...core.text import same, words
from ...agent.judge import changed_words, judge
from .base import MISSED, RIGHT, UNJUDGED, Exercise, Score, register


def unheard(reference, heard):
    a, b = words(reference), words(heard)
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return [w for op, i, j, _, _ in blocks if op != "equal" for w in a[i:j]]


@dataclass(frozen=True)
class Spoken:
    verdict: Judged
    better: str | None = None
    changed: frozenset = frozenset()
    unheard: tuple = ()


@register
class Say(Exercise):
    name = Step.SAY
    reviews = True
    rank = 2
    skill = Skill.SAY
    needs_voice = True

    def judge(self, item, answer) -> Spoken:
        if not answer:
            return Spoken(Judged.NONE)
        try:
            verdict, better = judge(self.models, True, item.use_zh, item.use_en, answer)
        except ModelError:
            return Spoken(Judged.UNJUDGED, unheard=tuple(unheard(item.use_en, answer)))
        if verdict == Judged.RIGHT and same(item.use_en, answer):
            return Spoken(Judged.RIGHT)
        if verdict == Judged.RIGHT:
            return Spoken(Judged.ALSO_RIGHT, better, frozenset(changed_words(answer, better) if better else ()))
        return Spoken(Judged.WRONG, unheard=tuple(unheard(item.use_en, answer)))

    def grade(self, item, said: Spoken, objection=None):
        """A model that did not answer must not move a review."""
        if said.verdict in (Judged.RIGHT, Judged.ALSO_RIGHT):
            return RIGHT
        if objection and said.verdict != Judged.NONE:
            return Score(0, objection=objection)
        return UNJUDGED if said.verdict == Judged.UNJUDGED else MISSED
