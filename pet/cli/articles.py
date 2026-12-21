from dataclasses import replace
from functools import partial

from . import screens, ui
from ..sessions.articles import Reading, RenderKind, english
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
        self.article, self.paragraphs = reading.open(article_id)
        self.at, self.lit, self.order = 0, "down", []
        self.failed, self.translating = set(), False

    def run(self):
        try:
            if not self.article.done and not self.translate(self.reading.translate(self.article.id)):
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
        lines = screens.article_lines(self.article, self.paragraphs, columns - len(ui.INDENT) - 1, self.failed,
                                      self.translating)
        return screens.pages(lines, max(4, rows - screens.READING_ROWS))

    def draw(self):
        pages = self.pages()
        self.at = min(self.at, len(pages) - 1)
        actions = screens.article_actions(any(p.target is None for p in self.paragraphs), self.translating)
        self.order = [*screens.reading_keys(self.speaker), *actions]
        if self.lit not in self.order:
            self.lit = self.order[0]
        ui.draw(screens.article_page(self.article, pages[self.at], self.at, len(pages), actions, self.lit,
                                     self.speaker))

    def translate(self, rendered):
        self.translating = True
        self.failed.clear()
        try:
            self.draw()
            for r in rendered:
                # Keys are read between pieces too, so Esc need not wait for a long paragraph to end.
                if r.kind == RenderKind.FAILED:
                    self.failed.add(r.n)
                elif r.kind == RenderKind.DONE:
                    self.paragraphs[r.n] = replace(self.paragraphs[r.n], target=r.text)
                if r.kind != RenderKind.PIECE:
                    self.article = replace(self.article, translated=sum(p.target is not None for p in self.paragraphs))
                    self.draw()
                if k := ui.key(timeout=0, echo=False):
                    if not self.handle(k):
                        return False
                    self.draw()
        finally:
            rendered.close()  # a paragraph left half done stops its model call now
            self.translating = False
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
            self.article = replace(self.article, view=self.reading.next_view(self.article))
            self.at = next(i for i, page in enumerate(self.pages()) if any(n >= first for n, _ in page))
        elif k == "tab" and self.speaker:
            on_page = {n for n, _ in self.pages()[self.at]}
            self.speaker.stop()
            self.speaker.say(" ".join(en for p in self.paragraphs if p.n in on_page
                                      and (en := english(self.article, p))))
        elif self.translating:
            pass
        elif k == "go_on" and any(p.target is None for p in self.paragraphs):
            return self.translate(self.reading.translate(self.article.id))
        elif k == "retranslate":
            self.paragraphs = [replace(p, target=None) for p in self.paragraphs]
            return self.translate(self.reading.retranslate(self.article.id))
        elif k == "look_up":
            if text := ui.line(T.look_up_ask):
                self.look_up(text)
        elif k == "rename":
            if title := ui.line(T.rename_ask):
                self.reading.rename(self.article.id, title)
                self.article = replace(self.article, title=title)
        elif k == "delete":
            if ui.press({"esc": Common.cancel, "delete": T.delete}, screens.delete_ask(self.article.title) + "  ") \
                    == "delete":
                self.reading.delete(self.article.id)
                ui.show(T.deleted)
                return False
        return True
