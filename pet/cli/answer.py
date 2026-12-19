from . import ui
from ..core.rules import FINE, MISHEARD
from ..texts import Common

OBJECTIONS = {"k": MISHEARD, "o": FINE}


class Quit(Exception):
    ...


def key(labels=None, replay=None, letters=False):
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
    text = ear.listen(chinese=True) if chinese else ear.listen()
    if not text:
        return None, None
    turn = log(text, ear.asr_ms)
    ui.show(Common.you_said.format(text=text))
    return text, turn
