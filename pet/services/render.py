"""Machine translation of an article, one paragraph at a time.

The paragraph before and its translation go along, as an earlier exchange, so names and terms stay the same
through the article. The translation streams; the caller keeps it once it is complete.
"""
from collections.abc import Iterator

from ..core.ports import ChatModel

LANGUAGES = {"en": "English", "zh": "Simplified Chinese"}
SYSTEM = """You translate an article from {source} into {target}, one paragraph at a time.
Translate each paragraph the user sends faithfully and naturally, keeping names and terms as in the paragraphs before.
Output only the translation: no notes, no quotes, no original text."""


def other(lang):
    """The language an article in `lang` is translated into."""
    return "zh" if lang == "en" else "en"


def most_tokens(source):
    """Room for the translation: Chinese takes about a token a character, English fewer."""
    return min(4000, 64 + 2 * len(source))


def stream(models: ChatModel, lang, source, before=None) -> Iterator[str]:
    """The paragraph `source`, written in `lang`, in the other language, piece by piece.
    `before`: the paragraph before it and its translation. ModelError if the model fails."""
    system = SYSTEM.format(source=LANGUAGES[lang], target=LANGUAGES[other(lang)])
    messages = [{"role": "system", "content": system}]
    if before:
        messages += [{"role": "user", "content": before[0]}, {"role": "assistant", "content": before[1]}]
    messages.append({"role": "user", "content": source})
    return models.chat(messages, max_tokens=most_tokens(source))
