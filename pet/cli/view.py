"""What a terminal screen is made of, independent of how ui.py draws it."""
import unicodedata
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Screen:
    """A whole screen: a title with optional progress, lines of content, and the keys that work here."""
    title: str
    body: tuple[str, ...] = ()
    keys: dict[str, str] = field(default_factory=dict)
    progress: tuple[int, int] | None = None


def width(text):
    """Columns the text takes in a terminal: Chinese characters take two."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def column(label, value, at):
    """`label`, then `value` starting at column `at` (at least two spaces apart); just the label without a value."""
    if not value:
        return label
    return label + " " * max(2, at - width(label)) + value
