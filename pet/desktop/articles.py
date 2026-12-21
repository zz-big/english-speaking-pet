from dataclasses import replace

from . import views
from .page import Page
from ..sessions.articles import Reading, RenderKind, english
from ..sessions.factory import Sessions
from ..texts import Articles as T


def run(page: Page, sessions: Sessions, speaker):
    reading = sessions.reading()
    try:
        browse(page, reading, speaker)
    finally:
        reading.close()


def browse(page: Page, reading: Reading, speaker):
    while True:
        page.show(views.articles(reading.all()))
        pick = page.wait("pick").value
        if pick != "paste":
            Reader(page, reading, pick, speaker).run()
        elif article_id := paste(page, reading):
            Reader(page, reading, article_id, speaker).run()


def paste(page: Page, reading: Reading):
    """The new article's id; None when the learner gave up or nothing was pasted."""
    page.show(views.pasting())
    while (a := page.wait("preview", "answer", "back")).name == "preview":
        page.add({"kind": "preview", "text": views.pasted(reading.preview(a.value or ""))})
    if a.name == "back":
        return None
    if not (article_id := reading.paste(a.value or "")):
        page.note(T.nothing, "bad")
    return article_id


class Reader:
    def __init__(self, page: Page, reading: Reading, article_id, speaker):
        self.page, self.reading, self.speaker = page, reading, speaker
        self.article, self.paragraphs = reading.open(article_id)
        self.failed, self.translating = set(), False
        self.word = None  # the last one looked up, as shown

    def draw(self):
        self.page.show(views.article(self.article, self.paragraphs, self.failed, self.translating, self.word))

    def run(self):
        """Until the learner goes back to the list, or deletes the article."""
        try:
            if not self.article.done and not self.translate(self.reading.translate(self.article.id)):
                return
            while True:
                self.draw()
                if not self.act(self.page.wait("view", "read", "word", "want", "look_up", "go_on", "retranslate",
                                               "rename", "delete", "back")):
                    return
        finally:
            self.speaker.stop()

    def translate(self, rendered):
        """Paragraph by paragraph, the learner reading and switching views meanwhile; False when they left."""
        self.translating = True
        self.failed.clear()
        try:
            self.draw()
            for r in rendered:
                if r.kind == RenderKind.FAILED:
                    self.failed.add(r.n)
                elif r.kind == RenderKind.DONE:
                    self.paragraphs[r.n] = replace(self.paragraphs[r.n], target=r.text)
                if r.kind != RenderKind.PIECE:
                    self.article = replace(self.article, translated=sum(p.target is not None for p in self.paragraphs))
                    self.draw()
                # Actions are taken between pieces too, so going back need not wait for a long paragraph to end.
                if a := self.page.poll("view", "read", "word", "want", "look_up", "back"):
                    if not self.act(a):
                        return False
                    self.draw()
        finally:
            rendered.close()  # a paragraph left half done stops its model call now
            self.translating = False
        return True

    def look_up(self, text):
        self.word = views.word(self.reading.look_up(text), text) if text else None

    def act(self, a):
        """False once the learner leaves the article."""
        if a.name == "back":
            return False
        if a.name == "view":
            self.article = replace(self.article, view=self.reading.next_view(self.article))
        elif a.name == "read":
            self.speaker.stop()
            if text := english(self.article, self.paragraphs[a.value]):
                self.speaker.say(text)
        elif a.name == "word":
            self.look_up(a.value)
        elif a.name == "want":
            self.reading.add_word(a.value)
            self.look_up(self.word["en"])
        elif a.name == "look_up":
            self.page.show(views.ask(T.look_up, T.look_up_ask))
            if (a := self.page.wait("answer", "back")).name == "answer":
                self.look_up((a.value or "").strip())
        elif a.name == "go_on":
            return self.translate(self.reading.translate(self.article.id))
        elif a.name == "retranslate":
            self.paragraphs = [replace(p, target=None) for p in self.paragraphs]
            return self.translate(self.reading.retranslate(self.article.id))
        elif a.name == "rename":
            self.page.show(views.ask(T.rename, T.rename_ask, self.article.title))
            if (a := self.page.wait("answer", "back")).name == "answer" and (title := (a.value or "").strip()):
                self.reading.rename(self.article.id, title)
                self.article = replace(self.article, title=title)
        elif a.name == "delete":
            self.page.show(views.delete_ask(self.article.title))
            if self.page.wait("delete", "back").name == "delete":
                self.reading.delete(self.article.id)
                self.page.note(T.deleted)
                return False
        return True
