from . import views
from .page import Page
from ..sessions.views import Ahead
from ..texts import Menu

SOON = 3


def onward(page: Page, title, lines, ahead: Ahead, more=None):
    """The end of a step of the day. Returns the step to go to, "more" when the learner asked for `more`, or None for
    the home page; with neither a next step nor more to offer, the lines are a note and the home page follows."""
    if not ahead.step and not more:
        page.note("\n".join([*lines, *([Menu.day_done] if ahead.day_done else [])]), "good")
        return None
    page.show(views.onward(title, lines, ahead, more, SOON))
    a = page.wait("next", "more", "back", timeout=SOON if ahead.step else None)
    if a is None or a.name == "next":
        return ahead.step
    return "more" if a.name == "more" else None
