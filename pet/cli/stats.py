"""Statistics in the terminal; the figures come from pet/sessions/stats.py."""
from . import screens, ui
from ..core.rules import HARD_AFTER
from ..sessions.factory import Sessions
from ..sessions.stats import MIN_REVIEWS, TARGET


def show(sessions: Sessions, drill_for):
    while True:
        s = sessions.summary()
        ui.draw(screens.stats(s, MIN_REVIEWS, TARGET, HARD_AFTER))
        k = ui.key(echo=False)
        if k.isdigit() and 1 <= int(k) <= len(s.forgotten):
            detail(sessions, s.forgotten[int(k) - 1].entry_id, drill_for)
        elif k in ("enter", "esc", "q"):
            return


def detail(sessions: Sessions, entry_id, drill_for):
    item, confusions, skills = sessions.detail(entry_id)
    ui.draw(screens.detail(item, confusions, skills))
    if ui.key(echo=False) == "p":
        drill_for().practise_one(item)


def tech(sessions: Sessions):
    """./talk --tech"""
    ui.draw(screens.tech(*sessions.tech()))
