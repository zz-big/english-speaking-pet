import json
import re
from collections.abc import Iterator

from ..core.ports import Truncated
from .runtime import Runner

SYSTEM = """You are a warm, curious friend chatting by voice with an adult Chinese learner of English.
React in one short sentence, then ask at most one simple question. Prefer what, why, how, who or where over yes/no questions.
{level}
Never correct or comment on the learner's English; react to what they mean.
The text comes from speech recognition and may contain wrong words. If it makes no sense, say you did not catch it and ask again.
Plain spoken English only: no emoji, no lists, no Chinese."""
LEVELS = {"beginner": "The learner is a beginner. Use only the most common words. Every sentence has at most 7 words.",
          "intermediate": "Use everyday words and sentences of at most 15 words.",
          "advanced": "Use natural, varied English as with a fluent friend."}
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
FOCUS = """
In this chat, help the learner practise {}. Every question you ask should be one whose natural answer needs
it, such as "{}".
Never name or explain the grammar."""
FOCUS_ON = {"tense": ("the past tense", "What did you do last weekend?"),
            "agreement": ("talking about another person (he / she does)", "What does your sister do on weekends?"),
            "plural": ("plurals", "How many friends came?"),
            "article": ("a / an / the", "What does it look like?"),
            "verb_form": ("verbs like want to, like to, enjoy", "What do you want to do this weekend?"),
            "preposition": ("in / on / at for time and place", "Where and when do you usually meet?")}
KNOWN = """
What you remember about the learner from earlier chats. Bring up one of them only when it fits the talk, as a friend
would; never list them, never ask what you already know.
- {}"""
KNOWN_AS = {"job": "works as: {value}", "city": "lives in: {value}", "family": "family: {value}",
            "hobby": "likes: {value}", "goal": "working towards: {value}", "event": "event: {value}{date}"}
NOTES = """You keep short notes on a voice chat between a friend (assistant) and an adult learner of English (user),
so the chat can go on once its old lines are dropped. You get the notes so far and the next lines.
notes: the updated notes, at most 60 words, plain English, about the learner in the third person: what was talked about,
what the learner said about their life, and the questions the friend already asked. Only what the lines say; add nothing."""
NOTES_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["notes"],
                "properties": {"notes": {"type": "string"}}}
NOTES_MOST_WORDS = 90
EARLIER = "\nEarlier in this chat (your notes): {}"
SORRY = "Sorry, could you say that again?"
OPENING = "(Start: greet me briefly and ask one easy question.)"
OPENING_ON = ("(Start: today is {today}. Greet me briefly and ask one easy question about this, which I told you "
              "before: {topic}. Add nothing else about my life.)")


def persona(level, phrases, known=(), practise=None):
    system = SYSTEM.format(level=LEVELS[level])
    if known:
        system += KNOWN.format("\n- ".join(map(known_line, known)))
    if practise:
        system += FOCUS.format(*FOCUS_ON[practise])
    if phrases:
        system += PHRASES.format("\n- ".join(phrases))
    return system


def with_notes(system, notes):
    return system + EARLIER.format(notes) if notes else system


def notes(run: Runner, before, lines):
    said = [{"who": "friend" if m["role"] == "assistant" else "learner", "text": m["content"]} for m in lines]
    a = run.ask("summarize", NOTES, json.dumps({"notes": before, "lines": said}, ensure_ascii=False), NOTES_SCHEMA,
                max_tokens=160, valid=lambda a: 0 < len(a["notes"].split()) <= NOTES_MOST_WORDS)
    return a["notes"].strip()


def known_line(f):
    return KNOWN_AS[f.slot].format(value=f.value, date=f" on {f.date}" if f.date else "")


def opening(topic=None, today=""):
    text = OPENING_ON.format(today=today, topic=known_line(topic)) if topic else OPENING
    return [{"role": "user", "content": text}]


def easier(line):
    return [{"role": "user", "content": EASIER.format(line)}]


def reply(run: Runner, task, system, messages) -> Iterator[str]:
    return sentences(cut_short(run.chat(task, [{"role": "system", "content": system}, *messages])))


def cut_short(pieces):
    """A reply is kept short by its token limit: one that reaches it still stands as far as it got."""
    try:
        yield from pieces
    except Truncated:
        pass


def chinese(run: Runner, text):
    return run.ask("translate_line", "Translate into natural Simplified Chinese.", text, TRANSLATE_SCHEMA)["zh"]


def hint(run: Runner, friend):
    a = run.ask("hint", HINT, HINT_INPUT.format(friend=friend), HINT_SCHEMA)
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
