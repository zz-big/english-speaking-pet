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
        rows = len(s.forgotten) + bool(s.too_easy)
        k, at = ui.pick(partial(screens.stats, s, MIN_REVIEWS, TARGET, HARD_AFTER), rows, at)
        if k == "enter" and at < len(s.forgotten):
            detail(sessions, s.forgotten[at].entry_id, drill_for)
        elif k == "enter" and s.too_easy:
            too_easy(sessions)
        elif k in ("enter", "esc"):
            return


def too_easy(sessions: Sessions):
    at = 0
    while items := sessions.too_easy():
        at = min(at, len(items) - 1)
        k, at = ui.pick(partial(screens.too_easy, items), len(items), at)
        if k == "enter":
            sessions.bring_back(items[at].id)
        elif k == "esc":
            return


def detail(sessions: Sessions, entry_id, drill_for):
    item, confusions, skills = sessions.detail(entry_id)
    ui.draw(screens.detail(item, confusions, skills))
    if ui.press({"practise": Detail.practise, "esc": Common.back}, gap=True) == "practise":
        drill_for().practise_one(item)


def tech(sessions: Sessions):
    ui.draw(screens.tech(*sessions.tech()))
