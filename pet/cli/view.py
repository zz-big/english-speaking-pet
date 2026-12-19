import unicodedata
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Screen:
    title: str
    body: tuple[str, ...] = ()
    keys: dict[str, str] = field(default_factory=dict)
    progress: tuple[int, int] | None = None


def width(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def column(label, value, at):
    if not value:
        return label
    return label + " " * max(2, at - width(label)) + value
