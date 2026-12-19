from collections.abc import Iterator

from ..core.ports import ChatModel

LANGUAGES = {"en": "English", "zh": "Simplified Chinese"}
SYSTEM = """You translate an article from {source} into {target}, one paragraph at a time.
Translate each paragraph the user sends faithfully and naturally, keeping names and terms as in the paragraphs before.
Output only the translation: no notes, no quotes, no original text."""


def other(lang):
    return "zh" if lang == "en" else "en"


def most_tokens(source):
    """Chinese takes about a token a character, English fewer."""
    return min(4000, 64 + 2 * len(source))


def stream(models: ChatModel, lang, source, before=None) -> Iterator[str]:
    # The paragraph before goes along as an earlier exchange, so names and terms stay the same.
    system = SYSTEM.format(source=LANGUAGES[lang], target=LANGUAGES[other(lang)])
    messages = [{"role": "system", "content": system}]
    if before:
        messages += [{"role": "user", "content": before[0]}, {"role": "assistant", "content": before[1]}]
    messages.append({"role": "user", "content": source})
    return models.chat(messages, max_tokens=most_tokens(source))
