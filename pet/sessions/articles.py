from collections.abc import Iterator
from dataclasses import dataclass, replace
from enum import StrEnum

from ..core import context
from ..core.model import ARTICLE_VIEWS, Article, Paragraph
from ..core.ports import Articles, Library, Memories, ModelError
from ..core.rules import KNOWN, NEW, Language
from ..core.text import base_word, printable, split_article
from ..agent import render
from .background import Background
from .views import Studied, WordView


class RenderKind(StrEnum):
    PIECE = "piece"  # more of the paragraph's translation
    DONE = "done"  # text: the whole translation, kept
    FAILED = "failed"  # translating stops here, to go on later


@dataclass(frozen=True)
class Rendered:
    kind: RenderKind
    n: int
    text: str = ""


def english(article: Article, p: Paragraph):
    return p.source if article.lang == Language.ENGLISH else p.target


def chinese(article: Article, p: Paragraph):
    return p.source if article.lang == Language.CHINESE else p.target


class Reading:
    def __init__(self, articles: Articles, models=None, translator="", background: Background | None = None,
                 library: Library | None = None, memories: Memories | None = None):
        self.library, self.memories = library, memories
        self.articles, self.models, self.translator = articles, models, translator
        # Terms are found on the other model slot while the next paragraph renders.
        self.background = background or Background()
        self.finding = []

    def all(self) -> list[Article]:
        return self.articles.all()

    @staticmethod
    def preview(text, *, title_only=None):
        """(title, lang, paragraphs) as paste() would keep them, or None: nothing to keep."""
        return split_article(text, title_only=title_only)

    def paste(self, text, *, title_only=None) -> int | None:
        if not (parts := self.preview(text, title_only=title_only)):
            return None
        return self.articles.add(*parts)

    def open(self, article_id) -> tuple[Article, list[Paragraph]]:
        self.articles.opened(article_id)
        return self.articles.get(article_id), self.articles.paragraphs(article_id)

    def translate(self, article_id) -> Iterator[Rendered]:
        article = self.articles.get(article_id)
        paragraphs = self.articles.paragraphs(article_id)
        finding = self.finding = []
        for i, p in enumerate(paragraphs):
            if p.target is not None:
                continue
            before = paragraphs[i - 1] if i else None
            pair = (before.source, before.target) if before and before.target else None
            for f in finding[:-1]:  # the latest paragraph's terms may still be coming; it goes along whole as the pair
                f.result()
            glossary = context.glossary_for(p.source, self.articles.terms(article_id))
            pieces = []
            try:
                for piece in render.render(self.models, article.lang, p.source, pair, glossary):
                    pieces.append(piece)
                    yield Rendered(RenderKind.PIECE, p.n, piece)
            except ModelError:
                yield Rendered(RenderKind.FAILED, p.n)
                return
            if not (target := printable("".join(pieces)).strip()):
                yield Rendered(RenderKind.FAILED, p.n)
                return
            self.articles.translated(article_id, p.n, target, self.translator)
            paragraphs[i] = Paragraph(p.n, p.source, target, self.translator)
            finding.append(self.background.submit(self._find_terms, article_id, article.lang, p.n, p.source, target))
            yield Rendered(RenderKind.DONE, p.n, target)
        for f in finding:
            f.result()

    def _find_terms(self, article_id, lang, n, source, target):
        try:
            self.articles.add_terms(article_id, n, render.terms(self.models, lang, source, target))
        except ModelError:
            pass  # the glossary only helps; the paragraph before still goes along

    def look_up(self, text) -> WordView | None:
        """A word of the article in the project's dictionary, whatever its form; None when it has none."""
        if not (word := base_word(text)) or not (item := self.library.word(word)):
            return None
        studied = Studied.STUDYING if item.step not in (NEW, KNOWN) else \
            Studied.WAITING if item.step == NEW and self.memories.wanted(item.id) else Studied.ADDABLE
        return WordView(item, tuple(self.library.senses(item.id)), studied)

    def add_word(self, entry_id):
        self.memories.want(entry_id)

    def _wait_for_terms(self):
        """Terms still being found come from the old translation: they land before it is cleared, not after."""
        for f in self.finding:
            f.result()

    def retranslate(self, article_id) -> Iterator[Rendered]:
        self._wait_for_terms()
        self.articles.untranslate(article_id)
        return self.translate(article_id)

    def rename(self, article_id, title) -> str:
        """The title as kept; empty when there was nothing to keep, and the old one stays."""
        if title := printable(title).strip():
            self.articles.rename(article_id, title)
        return title

    def next_view(self, article: Article):
        view = ARTICLE_VIEWS[(ARTICLE_VIEWS.index(article.view) + 1) % len(ARTICLE_VIEWS)]
        self.articles.set_view(article.id, view)
        return view

    def delete(self, article_id):
        self._wait_for_terms()
        self.articles.delete(article_id)

    def close(self):
        self.background.close(wait=False)


class OpenArticle:
    """An article being read: as shown, and kept as it changes."""

    def __init__(self, reading: Reading, article_id):
        self.reading = reading
        self.article, self.paragraphs = reading.open(article_id)
        self.failed, self.translating = set(), False

    @property
    def unfinished(self):
        return any(p.target is None for p in self.paragraphs)

    def translate(self, again=False) -> Iterator[bool]:
        """Stops between the pieces for the learner's keys, True when what is shown has changed. Closed early, it
        leaves the paragraph half done and stops its model call."""
        self.translating = True
        self.failed.clear()
        if again:
            self.paragraphs = [replace(p, target=None) for p in self.paragraphs]
            self.article = replace(self.article, translated=0)
        rendered = (self.reading.retranslate if again else self.reading.translate)(self.article.id)
        try:
            yield True
            for r in rendered:
                if r.kind == RenderKind.FAILED:
                    self.failed.add(r.n)
                elif r.kind == RenderKind.DONE:
                    self.paragraphs[r.n] = replace(self.paragraphs[r.n], target=r.text)
                    self.article = replace(self.article, translated=sum(p.target is not None for p in self.paragraphs))
                yield r.kind != RenderKind.PIECE
        finally:
            rendered.close()
            self.translating = False

    def next_view(self):
        self.article = replace(self.article, view=self.reading.next_view(self.article))

    def rename(self, title):
        if title := self.reading.rename(self.article.id, title):
            self.article = replace(self.article, title=title)

    def delete(self):
        self.reading.delete(self.article.id)
