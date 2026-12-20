from typing import TYPE_CHECKING

from ..core.model import Article, Paragraph, Term
from ..core.rules import ArticleView, Language
from . import sql
from .rows import timed, values_of

if TYPE_CHECKING:
    from .store import Database


class SqlArticles:
    def __init__(self, db: "Database"):
        self.db = db

    def all(self):
        return [as_article(r) for r in self.db.all(sql.ARTICLES)]

    def get(self, article_id):
        row = self.db.one(sql.ARTICLE, article_id)
        return as_article(row) if row else None

    def add(self, title, lang, paragraphs):
        with self.db.transaction():
            article_id = self.db.run(sql.ADD_ARTICLE, title, lang, self.db.now()).lastrowid
            for n, source in enumerate(paragraphs):
                self.db.run(sql.ADD_PARAGRAPH, article_id, n, source)
        return article_id

    def paragraphs(self, article_id):
        return [Paragraph(**r) for r in map(values_of, self.db.all(sql.PARAGRAPHS, article_id))]

    def translated(self, article_id, n, target, model):
        self.db.run(sql.SET_TARGET, target, model, article_id, n)

    def untranslate(self, article_id):
        with self.db.transaction():
            self.db.run(sql.CLEAR_TARGETS, article_id)
            self.db.run(sql.DELETE_TERMS, article_id)

    def terms(self, article_id):
        return [Term(r["term"], r["translation"]) for r in map(values_of, self.db.all(sql.TERMS, article_id))]

    def add_terms(self, article_id, n, terms):
        with self.db.transaction():
            for t in terms:
                self.db.run(sql.ADD_TERM, article_id, t.source, t.target, n)

    def opened(self, article_id):
        self.db.run(sql.READ_ARTICLE, self.db.now(), article_id)

    def rename(self, article_id, title):
        self.db.run(sql.RENAME_ARTICLE, title, article_id)

    def set_view(self, article_id, view):
        self.db.run(sql.SET_VIEW, view, article_id)

    def delete(self, article_id):
        with self.db.transaction():
            self.db.run(sql.DELETE_PARAGRAPHS, article_id)
            self.db.run(sql.DELETE_TERMS, article_id)
            self.db.run(sql.DELETE_ARTICLE, article_id)


def as_article(row):
    v = timed(row, "created_at", "read_at")
    return Article(**v | {"lang": Language(v["lang"]), "view": ArticleView(v["view"])})
