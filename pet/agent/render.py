from collections.abc import Iterator

from ..core.model import Term
from ..core.rules import Language, Task
from .runtime import Runner

LANGUAGES = {Language.ENGLISH: "English", Language.CHINESE: "Simplified Chinese"}
RENDER_PROMPT = """You translate an article from {source} into {target}, one paragraph at a time.
Translate each paragraph faithfully and naturally, keeping names and terms as in the paragraphs before.
Output only the translation: no notes, no quotes, no original text."""
# Given the bare paragraph, the model does what it asks: it answers a question, or writes the story.
RENDER_INPUT = "Translate this paragraph into {target}:\n\n{source}"
RENDER_GLOSSARY = "\nTranslate these as before: {}"
TERMS_PROMPT = """You keep the glossary for translating one article from {source} into {target}.
You get one paragraph and its translation. List what must be translated the same way every time it comes back:
names of people, companies, organisations, places and products, and technical terms. Everyday words are not terms.
source: the term exactly as written in the paragraph; target: the exact words the translation uses for it.
At most 5, names first. An empty list if there are none.
Example: "Tim Cook said Apple will open a store in Chengdu." gives three terms, Tim Cook, Apple and Chengdu,
each with the words its translation uses for it."""
TERMS_INPUT = "Paragraph: {source}\nTranslation: {target}"
TERMS_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["terms"],
                "properties": {"terms": {"type": "array", "maxItems": 5, "items": {
                    "type": "object", "additionalProperties": False, "required": ["source", "target"],
                    "properties": {"source": {"type": "string"}, "target": {"type": "string"}}}}}}


def other(lang):
    return Language.CHINESE if lang == Language.ENGLISH else Language.ENGLISH


def most_tokens(source):
    """Chinese takes about a token a character, English fewer."""
    return min(4000, 64 + 2 * len(source))


def render(run: Runner, lang, source, before=None, glossary=()) -> Iterator[str]:
    # The paragraph before goes along as an earlier exchange, so names and terms stay the same.
    system = RENDER_PROMPT.format(source=LANGUAGES[lang], target=LANGUAGES[other(lang)])
    if glossary:
        system += RENDER_GLOSSARY.format("; ".join(f"{t.source} = {t.target}" for t in glossary))

    def asked(paragraph):
        return {"role": "user", "content": RENDER_INPUT.format(target=LANGUAGES[other(lang)], source=paragraph)}
    messages = [{"role": "system", "content": system}]
    if before:
        messages += [asked(before[0]), {"role": "assistant", "content": before[1]}]
    messages.append(asked(source))
    return run.chat(Task.RENDER, messages, max_tokens=most_tokens(source))


def terms(run: Runner, lang, source, target) -> list[Term]:
    """Only pairs found in both texts are kept: the model may not invent either side."""
    system = TERMS_PROMPT.format(source=LANGUAGES[lang], target=LANGUAGES[other(lang)])
    a = run.ask(Task.TERMS, system, TERMS_INPUT.format(source=source, target=target), TERMS_SCHEMA, max_tokens=300)
    found = [Term(t["source"].strip(), t["target"].strip()) for t in a["terms"]]
    return [t for t in found if t.source and t.target and t.source in source and t.target in target]
