from dataclasses import dataclass, replace

from ..core import context


@dataclass(frozen=True)
class Conversation:
    """The talk as the model sees it. Every change gives a new value, so taking a turn back is going back to the
    value before it."""
    lines: tuple[dict, ...] = ()  # {"role": "user" | "assistant", "content": ...}, never changed once made
    notes: str = ""
    folded: int = 0  # lines[:folded] are in the notes
    used: frozenset[str] = frozenset()  # targets the learner has said

    @property
    def last(self) -> str:
        return self.lines[-1]["content"]

    def said(self, text, used=()):
        return replace(self, lines=(*self.lines, {"role": "user", "content": text}), used=self.used | set(used))

    def replied(self, text):
        return replace(self, lines=(*self.lines, {"role": "assistant", "content": text}))

    def window(self) -> list[dict]:
        """What goes along with the notes: the lines not folded into them that fit."""
        return context.fit(list(self.lines[self.folded:]))

    def to_fold(self) -> tuple[tuple[dict, ...], int] | None:
        """The oldest lines outside the notes that should go into them next, and where they end."""
        n = context.to_fold(list(self.lines[self.folded:]))
        return (self.lines[self.folded:self.folded + n], self.folded + n) if n else None

    def noted(self, notes, end, basis):
        """Notes written for `basis`, the first `end` lines as they were: kept only if those are still the talk."""
        return replace(self, notes=notes, folded=end) if self.lines[:end] == basis else self

    def taken_back(self, before: "Conversation"):
        """Back to `before`, keeping notes written since if they hold none of the lines taken back."""
        return before.noted(self.notes, self.folded, self.lines[:self.folded]) if self.folded > before.folded \
            else before
