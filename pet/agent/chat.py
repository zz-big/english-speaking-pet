import re
from collections.abc import Iterator

from ..core.ports import ChatModel, StructuredModel

SYSTEM = """You are a warm, curious friend chatting by voice with an adult Chinese learner of English.
React in one short sentence, then ask at most one simple question. Prefer what, why, how, who or where over yes/no questions.
{level}
Never correct or comment on the learner's English; react to what they mean.
The text comes from speech recognition and may contain wrong words. If it makes no sense, say you did not catch it and ask again.
Plain spoken English only: no emoji, no lists, no Chinese."""
PHRASES = """
The learner is practising the words and sentences below. When the talk allows, ask about a situation in their own life
where they would use one, so that they get to say it. Never say these sentences yourself.
- {}"""
HINT = """You help an adult Chinese learner who does not know what to say next.
You get what their friend just said. Invent a simple, believable reply from the learner's side.
reply_en: that reply, one short sentence starting with "I", "We", "My", "Yes" or "No". Never repeat the friend's words as the reply.
reply_zh: the same reply in natural Simplified Chinese."""
HINT_INPUT = "Friend: {friend}"
HINT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reply_en", "reply_zh"],
               "properties": {"reply_en": {"type": "string"}, "reply_zh": {"type": "string"}}}
TRANSLATE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["zh"],
                    "properties": {"zh": {"type": "string"}}}
EASIER = """Rewrite this for a beginner who did not understand it: {}
Keep the same meaning and the same question. Use at most 6 very common words per sentence. Output only the new text."""
SORRY = "Sorry, could you say that again?"
OPENING = "(Start: greet me briefly and ask one easy question.)"


def persona(level, phrases):
    system = SYSTEM.format(level=level)
    if phrases:
        system += PHRASES.format("\n- ".join(phrases))
    return system


def opening():
    return [{"role": "user", "content": OPENING}]


def easier(line):
    return [{"role": "user", "content": EASIER.format(line)}]


def reply(models: ChatModel, system, messages) -> Iterator[str]:
    return sentences(models.chat([{"role": "system", "content": system}, *messages]))


def chinese(models: StructuredModel, text):
    return models.ask("Translate into natural Simplified Chinese.", text, TRANSLATE_SCHEMA)["zh"]


def hint(models: StructuredModel, friend):
    a = models.ask(HINT, HINT_INPUT.format(friend=friend), HINT_SCHEMA)
    return a["reply_zh"], a["reply_en"]


def sentences(pieces):
    """So speech can start early."""
    buf = ""
    for piece in pieces:
        buf += piece
        while m := re.search(r"[.!?][\"')]*\s+", buf):
            yield buf[:m.end()].strip()
            buf = buf[m.end():]
    if buf.strip():
        yield buf.strip()
