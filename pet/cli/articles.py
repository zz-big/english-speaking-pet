import contextlib
from functools import partial

from . import screens, ui
from ..sessions.articles import OpenArticle, Reading, english
from ..sessions.factory import Sessions
from ..sessions.views import Studied
from ..texts import Articles as T
from ..texts import Common


def run(sessions: Sessions, speaker):
    reading = sessions.reading()
    try:
        browse(reading, speaker if sessions.hears else None)
    finally:
        reading.close()


def browse(reading: Reading, speaker):
    at = 0
    while True:
        items = reading.all()[:screens.ARTICLES_LISTED]
        at = min(at, max(0, len(items) - 1))
        k, at = ui.pick(partial(screens.articles, items), len(items) + 1, at)
        if k == "enter" and at < len(items):
            Page(reading, items[at].id, speaker).run()
        elif k == "enter":
            if (text := ui.paste(partial(screens.pasting, reading.preview))) is None:
                continue
            if article_id := reading.paste(text):
                Page(reading, article_id, speaker).run()
            else:
                ui.show(T.nothing)
                ui.press({"enter": Common.go_on})
        elif k == "esc":
            return


class Page:
    def __init__(self, reading: Reading, article_id, speaker):
        self.reading, self.speaker = reading, speaker
        self.open = OpenArticle(reading, article_id)
        self.at, self.lit, self.order = 0, "down", []

    def run(self):
        try:
            if not self.open.article.done and not self.translate():
                return
            while True:
                self.draw()
                if not self.handle(ui.key(echo=False)):
                    return
        finally:
            if self.speaker:
                self.speaker.stop()

    def pages(self):
        columns, rows = ui.size()
        lines = screens.article_lines(self.open.article, self.open.paragraphs, columns - len(ui.INDENT) - 1,
                                      self.open.failed, self.open.translating)
        return screens.pages(lines, max(4, rows - screens.READING_ROWS))

    def draw(self):
        pages = self.pages()
        self.at = min(self.at, len(pages) - 1)
        actions = screens.article_actions(self.open.unfinished, self.open.translating)
        self.order = [*screens.reading_keys(self.speaker), *actions]
        if self.lit not in self.order:
            self.lit = self.order[0]
        ui.draw(screens.article_page(self.open.article, pages[self.at], self.at, len(pages), actions, self.lit,
                                     self.speaker))

    def translate(self, again=False):
        with contextlib.closing(self.open.translate(again)) as steps:
            for changed in steps:
                if changed:
                    self.draw()
                # Keys are read between pieces too, so Esc need not wait for a long paragraph to end.
                if k := ui.key(timeout=0, echo=False):
                    if not self.handle(k):
                        return False
                    self.draw()
        return True

    def look_up(self, text):
        found = self.reading.look_up(text)
        ui.show(*screens.word(found, text))
        addable = found and found.studied == Studied.ADDABLE
        if ui.press(({"want": T.add_word} if addable else {}) | {"esc": Common.back}, gap=True) == "want":
            self.reading.add_word(found.item.id)

    def handle(self, k):
        if k in ("left", "right"):
            self.lit = self.order[(self.order.index(self.lit) + (1 if k == "right" else -1)) % len(self.order)]
            return True
        if k == "enter":
            k = self.lit
        if k == "esc":
            return False
        if k == "down":
            self.at += 1
        elif k == "up":
            self.at = max(0, self.at - 1)
        elif k == "a":
            first = self.pages()[self.at][0][0]  # stay at the paragraph the page starts with
            self.open.next_view()
            self.at = next(i for i, page in enumerate(self.pages()) if any(n >= first for n, _ in page))
        elif k == "tab" and self.speaker:
            on_page = {n for n, _ in self.pages()[self.at]}
            self.speaker.stop()
            self.speaker.say(" ".join(en for p in self.open.paragraphs if p.n in on_page
                                      and (en := english(self.open.article, p))))
        elif self.open.translating:
            pass
        elif k == "go_on" and self.open.unfinished:
            return self.translate()
        elif k == "retranslate":
            return self.translate(again=True)
        elif k == "look_up":
            if text := ui.line(T.look_up_ask):
                self.look_up(text)
        elif k == "rename":
            if title := ui.line(T.rename_ask):
                self.open.rename(title)
        elif k == "delete":
            ask = screens.delete_ask(self.open.article.title) + "  "
            if ui.press({"esc": Common.cancel, "delete": T.delete}, ask) == "delete":
                self.open.delete()
                ui.show(T.deleted)
                return False
        return True
