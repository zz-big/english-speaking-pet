import difflib
from dataclasses import replace

from ...core.model import Score
from ...core.rules import Judged, Result, Skill, Step
from ...core.text import same, words
from ..judging import Verdict, verdict_on
from .base import MISSED, RIGHT, Exercise, register


def unheard(reference, heard):
    a, b = words(reference), words(heard)
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return [w for op, i, j, _, _ in blocks if op != "equal" for w in a[i:j]]


@register
class Say(Exercise):
    name = Step.SAY
    reviews = True
    rank = 2
    skill = Skill.SAY
    needs_voice = True

    def judge(self, item, answer) -> Verdict:
        if not answer:
            return Verdict(Judged.NONE)
        v = verdict_on(self.models, True, item.use_zh, item.use_en, answer)
        if v.verdict != Judged.RIGHT:
            return replace(v, unheard=tuple(unheard(item.use_en, answer)))
        return v if same(item.use_en, answer) else replace(v, verdict=Judged.ALSO_RIGHT)

    def grade(self, item, said: Verdict, objection=None):
        """A model that did not answer must not move a review."""
        if said.verdict in (Judged.RIGHT, Judged.ALSO_RIGHT):
            return RIGHT
        if objection and said.verdict != Judged.NONE:
            return Score(objection=objection)
        return Result.UNJUDGED if said.verdict == Judged.UNJUDGED else MISSED
