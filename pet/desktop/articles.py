import contextlib

from . import views
from .page import Page
from ..sessions.articles import OpenArticle, Reading, english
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
    while (a := page.wait("preview", "paste", "back")).name == "preview":
        parts = reading.preview(a.value["text"], title_only=a.value["titleOnly"])
        page.add({"kind": "preview", "text": views.pasted(parts)})
    if a.name == "back":
        return None
    if not (article_id := reading.paste(a.value["text"], title_only=a.value["titleOnly"])):
        page.note(T.nothing, "bad")
    return article_id


class Reader:
    def __init__(self, page: Page, reading: Reading, article_id, speaker):
        self.page, self.reading, self.speaker = page, reading, speaker
        self.open = OpenArticle(reading, article_id)
        self.word = None  # the last one looked up, as shown

    def draw(self):
        o = self.open
        self.page.show(views.article(o.article, o.paragraphs, o.failed, o.translating, self.word))

    def run(self):
        """Until the learner goes back to the list, or deletes the article."""
        try:
            if not self.open.article.done and not self.translate():
                return
            while True:
                self.draw()
                if not self.act(self.page.wait("view", "read", "word", "want", "look_up", "go_on", "retranslate",
                                               "rename", "delete", "back")):
                    return
        finally:
            self.speaker.stop()

    def translate(self, again=False):
        """Paragraph by paragraph, the learner reading and switching views meanwhile; False when they left."""
        with contextlib.closing(self.open.translate(again)) as steps:
            for changed in steps:
                if changed:
                    self.draw()
                # Actions are taken between pieces too, so going back need not wait for a long paragraph to end.
                if a := self.page.poll("view", "read", "word", "want", "look_up", "back"):
                    if not self.act(a):
                        return False
                    self.draw()
        return True

    def look_up(self, text):
        self.word = views.word(self.reading.look_up(text), text) if text else None

    def act(self, a):
        """False once the learner leaves the article."""
        if a.name == "back":
            return False
        if a.name == "view":
            self.open.next_view()
        elif a.name == "read":
            self.speaker.stop()
            if text := english(self.open.article, self.open.paragraphs[a.value]):
                self.speaker.say(text)
        elif a.name == "word":
            self.look_up(a.value)
        elif a.name == "want":
            self.reading.add_word(a.value)
            if self.word:  # not closed meanwhile
                self.look_up(self.word["en"])
        elif a.name == "look_up":
            self.page.show(views.ask(T.look_up, T.look_up_ask))
            if (a := self.page.wait("answer", "back")).name == "answer":
                self.look_up((a.value or "").strip())
        elif a.name == "go_on":
            return self.translate()
        elif a.name == "retranslate":
            return self.translate(again=True)
        elif a.name == "rename":
            self.page.show(views.ask(T.rename, T.rename_ask, self.open.article.title))
            if (a := self.page.wait("answer", "back")).name == "answer" and (title := (a.value or "").strip()):
                self.open.rename(title)
        elif a.name == "delete":
            self.page.show(views.delete_ask(self.open.article.title))
            if self.page.wait("delete", "back").name == "delete":
                self.open.delete()
                self.page.note(T.deleted)
                return False
        return True
