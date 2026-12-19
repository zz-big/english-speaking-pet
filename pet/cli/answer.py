"""What the practice screens share: reading their keys, and an answer heard and shown back."""
from . import ui
from ..core.rules import FINE, MISHEARD
from ..texts import Common

OBJECTIONS = {"k": MISHEARD, "o": FINE}  # keys after a judged answer: it misheard me; mine is fine too


class Quit(Exception):
    """The learner left with Esc (or q where letters are not answers). Progress is saved after every answer."""


def key(labels=None, replay=None, letters=False):
    """Read a key, showing `labels` the first time. Esc quits and Tab calls `replay`;
    q and r do too where letters are not answers."""
    hint = "\n" + ui.keys(**labels) if labels else ""
    while True:
        k = ui.key(hint, echo=False)
        if k == "esc" or (k == "q" and not letters):
            raise Quit
        if replay and (k == "tab" or (k == "r" and not letters)):
            replay()
            hint = ""
            continue
        return k


def heard(ear, log, chinese=False):
    """Listen for an answer and have the session log it with `log(text, asr_ms)`. Return its text and the turn
    the session gave back (to mark it misheard later), or (None, None) when nothing usable was said."""
    text = ear.listen(chinese=True) if chinese else ear.listen()
    if not text:
        return None, None
    turn = log(text, ear.asr_ms)
    ui.show(Common.you_said.format(text=text))
    return text, turn
