"""The learner's own phrases."""
from ..core.ports import Records


def add(records: Records, en, zh, gap=""):
    """Add a phrase to learn; `gap` is the part to fill in, if it is in the English. Return False if it is there
    already."""
    return records.library.add_item(en, zh, "mine", gap if gap in en else "")
