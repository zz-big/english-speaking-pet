import difflib
from dataclasses import dataclass

from ...core.ports import ModelError
from ...core.text import same, words
from ...services.judge import changed_words, judge
from .base import MISSED, RIGHT, UNJUDGED, Exercise, register


def unheard(reference, heard):
    a, b = words(reference), words(heard)
    blocks = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return [w for op, i, j, _, _ in blocks if op != "equal" for w in a[i:j]]


@dataclass(frozen=True)
class Said:
    verdict: str
    better: str | None = None
    changed: frozenset = frozenset()
    unheard: tuple = ()


@register
class Say(Exercise):
    name = "say"
    reviews = True
    rank = 2
    skill = "say"
    needs_voice = True

    def judge(self, item, answer) -> Said:
        if not answer:
            return Said("none")
        try:
            verdict, better = judge(self.models, True, item.use_zh, item.use_en, answer)
        except ModelError:
            return Said("unjudged", unheard=tuple(unheard(item.use_en, answer)))
        if verdict == "right" and same(item.use_en, answer):
            return Said("right")
        if verdict == "right":
            return Said("also_right", better, frozenset(changed_words(answer, better)) if better else frozenset())
        return Said("wrong", unheard=tuple(unheard(item.use_en, answer)))

    @staticmethod
    def outcome(said: Said, objection=None):
        """A model that did not answer must not move a review."""
        if said.verdict in ("right", "also_right") or objection and said.verdict != "none":
            return RIGHT
        return UNJUDGED if said.verdict == "unjudged" else MISSED
