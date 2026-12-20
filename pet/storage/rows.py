import datetime as dt

from ..core.model import Item, Memory, Phrase
from ..core.rules import NEW, EntryKind, Skill
from ..core.text import printable


ITEM_FIELDS = ("id", "kind", "en", "zh", "use_en", "use_zh", "gap", "ipa", "note", "rank")


def as_phrase(r):
    return Phrase(r["id"], r["en"], tuple(f for f in (r["forms"] or "").split("|") if f))


def stamp(at: dt.datetime) -> str:
    """Stored times are UTC ISO text, so that comparing them as text compares the times."""
    return at.astimezone(dt.timezone.utc).isoformat()


def as_time(text):
    return dt.datetime.fromisoformat(text) if text else None


def timed(row, *fields):
    v = values_of(row)
    return v | {f: as_time(v[f]) for f in fields}


def values_of(row):
    """Text is made safe to print: library, keyboard and model text all end up on the terminal."""
    return {k: printable(v) if isinstance(v, str) else v for k, v in dict(row).items()}


def as_item(row, step=None, memory=None):
    v = values_of(row)
    return Item(**{f: v[f] for f in ITEM_FIELDS} | {"kind": EntryKind(v["kind"])}, mine=bool(v["mine"]),
                step=step or v.get("step") or NEW, memory=memory)


def as_memory(row):
    return Memory(Skill(row["skill"]), row["card"], as_time(row["due"]), row["lapses"])
