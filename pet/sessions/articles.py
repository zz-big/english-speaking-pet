from collections.abc import Iterator
from dataclasses import dataclass

from ..core.model import ARTICLE_VIEWS, Article, Paragraph
from ..core.ports import ModelError, Records
from ..core.text import printable, split_article
from ..services import render


@dataclass(frozen=True)
class Rendered:
    kind: str
    n: int
    text: str = ""


def english(article: Article, p: Paragraph):
    return p.source if article.lang == "en" else p.target


def chinese(article: Article, p: Paragraph):
    return p.source if article.lang == "zh" else p.target


class Reading:
    def __init__(self, records: Records, models=None, translator=""):
        self.articles, self.models, self.translator = records.articles, models, translator

    def all(self) -> list[Article]:
        return self.articles.all()

    def paste(self, text) -> int | None:
        if not (parts := split_article(text)):
            return None
        return self.articles.add(*parts)

    def open(self, article_id) -> tuple[Article, list[Paragraph]]:
        self.articles.opened(article_id)
        return self.articles.get(article_id), self.articles.paragraphs(article_id)

    def translate(self, article_id) -> Iterator[Rendered]:
        article = self.articles.get(article_id)
        paragraphs = self.articles.paragraphs(article_id)
        for i, p in enumerate(paragraphs):
            if p.target is not None:
                continue
            before = paragraphs[i - 1] if i else None
            context = (before.source, before.target) if before and before.target else None
            pieces = []
            try:
                for piece in render.stream(self.models, article.lang, p.source, context):
                    pieces.append(piece)
                    yield Rendered("piece", p.n, piece)
            except ModelError:
                yield Rendered("failed", p.n)
                return
            if not (target := printable("".join(pieces)).strip()):
                yield Rendered("failed", p.n)
                return
            self.articles.translated(article_id, p.n, target, self.translator)
            paragraphs[i] = Paragraph(p.n, p.source, target, self.translator)
            yield Rendered("done", p.n, target)

    def retranslate(self, article_id) -> Iterator[Rendered]:
        self.articles.untranslate(article_id)
        return self.translate(article_id)

    def rename(self, article_id, title):
        if title := printable(title).strip():
            self.articles.rename(article_id, title)

    def next_view(self, article: Article):
        view = ARTICLE_VIEWS[(ARTICLE_VIEWS.index(article.view) + 1) % len(ARTICLE_VIEWS)]
        self.articles.set_view(article.id, view)
        return view

    def delete(self, article_id):
        self.articles.delete(article_id)
