from . import views
from .page import Leave, Page
from ..core.rules import HARD_AFTER
from ..sessions.factory import Sessions
from ..sessions.stats import MIN_REVIEWS, TARGET


def show(page: Page, sessions: Sessions, practise_one):
    while True:
        page.show(views.stats(sessions.summary(), MIN_REVIEWS, TARGET, HARD_AFTER))
        pick = page.wait("pick").value
        if pick == "too_easy":
            too_easy(page, sessions)
        else:
            detail(page, sessions, pick, practise_one)


def too_easy(page: Page, sessions: Sessions):
    while items := sessions.too_easy():
        page.show(views.too_easy(items))
        if (a := page.wait("pick", "back")).name == "back":
            return
        sessions.bring_back(a.value)


def detail(page: Page, sessions: Sessions, entry_id, practise_one):
    item, confusions, skills = sessions.detail(entry_id)
    page.show(views.detail(item, confusions, skills))
    if page.wait("practise", "back").name == "practise":
        try:
            practise_one(item)
        except Leave as e:
            if not e.up:
                raise
