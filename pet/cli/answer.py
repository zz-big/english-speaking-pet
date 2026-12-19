from . import ui
from ..core.rules import FINE, MISHEARD
from ..texts import Common

OBJECTIONS = {"k": MISHEARD, "o": FINE}


class Quit(Exception):
    ...


def key(labels=None, replay=None, letters=False, back=True):
    again = ({"tab": replay} | ({} if letters else {"r": replay})) if replay else {}
    if labels:
        labels = labels | ({"tab": Common.again} if replay else {}) | ({"esc": Common.back} if back else {})
    while True:
        k = ui.press(labels, held=again, gap=True) if labels else ui.key(echo=False)
        if k == "esc" or (k == "q" and not letters):
            raise Quit
        if k in again:
            again[k]()
            continue
        return k


def heard(ear, log, chinese=False):
    text = ear.listen(chinese=True) if chinese else ear.listen()
    if not text:
        return None, None
    turn = log(text, ear.asr_ms)
    ui.show(Common.you_said.format(text=text))
    return text, turn
