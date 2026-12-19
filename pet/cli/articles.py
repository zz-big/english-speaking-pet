"""Articles in the terminal: the list, pasting a new one, and reading it page by page while it is translated.
The session (pet/sessions/articles.py) splits, translates and keeps them; this shows them and reads keys."""
from dataclasses import replace

from . import screens, ui
from ..sessions.articles import Reading, english
from ..sessions.factory import Sessions
from ..texts import Articles as T
from ..texts import Common


def run(sessions: Sessions, speaker):
    reading = sessions.reading()
    while True:
        items = reading.all()[:screens.ARTICLES_LISTED]
        ui.draw(screens.articles(items))
        k = ui.key(echo=False)
        if k.isdigit() and 1 <= int(k) <= len(items):
            Page(reading, items[int(k) - 1].id, speaker).run()
        elif k == "p":
            if (text := ui.text(T.paste_how)) is None:
                continue
            if article_id := reading.paste(text):
                Page(reading, article_id, speaker).run()
            else:
                ui.show(T.nothing)
                ui.key(ui.keys(enter=Common.go_on))
        elif k in ("esc", "q"):
            return


class Page:
    """One article being read: the page shown, its view, and the translation under way."""

    def __init__(self, reading: Reading, article_id, speaker):
        self.reading, self.speaker = reading, speaker
        self.article, self.paragraphs = reading.open(article_id)
        self.at = 0  # the page shown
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
            self.speaker.stop()

    def pages(self):
        columns, rows = ui.size()
        lines = screens.article_lines(self.article, self.paragraphs, columns - len(ui.INDENT) - 1, self.failed,
                                      self.translating)
        return screens.pages(lines, max(4, rows - screens.READING_ROWS))

    def draw(self):
        pages = self.pages()
        self.at = min(self.at, len(pages) - 1)
        can_translate = not self.translating and any(p.target is None for p in self.paragraphs)
        ui.draw(screens.article_page(self.article, pages[self.at], self.at, len(pages), can_translate))

    def translate(self, rendered):
        """Show each paragraph as its translation comes; keys work meanwhile. Return False when the learner left
        (the translation carries on next time)."""
        self.translating = True
        self.failed.clear()
        try:
            self.draw()
            for r in rendered:
                if r.kind == "piece":
                    continue
                if r.kind == "failed":
                    self.failed.add(r.n)
                else:
                    self.paragraphs[r.n] = replace(self.paragraphs[r.n], target=r.text)
                self.article = replace(self.article, translated=sum(p.target is not None for p in self.paragraphs))
                self.draw()
                if (k := ui.key(timeout=0, echo=False)) and not self.handle(k):
                    return False
        finally:
            self.translating = False
        return True

    def handle(self, k):
        """Act on a key; return False to leave the article."""
        if k in ("esc", "q"):
            return False
        if k == "enter":
            self.at += 1
        elif k == "b":
            self.at = max(0, self.at - 1)
        elif k == "v":
            first = self.pages()[self.at][0][0]  # stay at the paragraph the page starts with
            self.article = replace(self.article, view=self.reading.next_view(self.article))
            self.at = next(i for i, page in enumerate(self.pages()) if any(n >= first for n, _ in page))
        elif k == "tab":
            on_page = {n for n, _ in self.pages()[self.at]}
            self.speaker.stop()
            self.speaker.say(" ".join(en for p in self.paragraphs if p.n in on_page
                                      and (en := english(self.article, p))))
        elif self.translating:
            pass  # the rest waits until the translation under way is done
        elif k == "t" and any(p.target is None for p in self.paragraphs):
            return self.translate(self.reading.translate(self.article.id))
        elif k == "r":
            self.paragraphs = [replace(p, target=None) for p in self.paragraphs]
            return self.translate(self.reading.retranslate(self.article.id))
        elif k == "e":
            if title := ui.line(T.rename_ask):
                self.reading.rename(self.article.id, title)
                self.article = replace(self.article, title=title)
        elif k == "d":
            ui.show(screens.delete_ask(self.article.title))
            if ui.key(ui.keys(enter=T.delete, esc=Common.back)) == "enter":
                self.reading.delete(self.article.id)
                ui.show(T.deleted)
                return False
        return True
