from functools import partial

from . import screens, ui
from ..core.rules import HARD_AFTER
from ..sessions.factory import Sessions
from ..sessions.stats import MIN_REVIEWS, TARGET
from ..texts import Common, Detail


def show(sessions: Sessions, drill_for):
    at = 0
    while True:
        s = sessions.summary()
        k, at = ui.pick(partial(screens.stats, s, MIN_REVIEWS, TARGET, HARD_AFTER), len(s.forgotten), at)
        if k == "enter" and s.forgotten:
            detail(sessions, s.forgotten[at].entry_id, drill_for)
        elif k in ("enter", "esc"):
            return


def detail(sessions: Sessions, entry_id, drill_for):
    item, confusions, skills = sessions.detail(entry_id)
    ui.draw(screens.detail(item, confusions, skills))
    if ui.press({"practise": Detail.practise, "esc": Common.back}, gap=True) == "practise":
        drill_for().practise_one(item)


def tech(sessions: Sessions):
    ui.draw(screens.tech(*sessions.tech()))
