from . import ui
from ..core.rules import Objection
from ..texts import Common

OBJECTIONS = {"q": Objection.MISHEARD, "w": Objection.FINE}


class Quit(Exception):
    ...


def key(labels=None, replay=None, back=True):
    again = {"tab": replay} if replay else {}
    if labels:
        labels = labels | ({"tab": Common.again} if replay else {}) | ({"esc": Common.back} if back else {})
    while True:
        k = ui.press(labels, held=again, gap=True) if labels else ui.key(echo=False)
        if k == "esc":
            raise Quit
        if k in again:
            again[k]()
            continue
        return k


def heard(ear, log, chinese=False):
    h = ear.listen(chinese=True) if chinese else ear.listen()
    if not (text := h.text):
        return None, None
    turn = log(text, h.asr_ms)
    ui.show(Common.you_said.format(text=text))
    return text, turn
