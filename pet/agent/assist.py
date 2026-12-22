import json
import re

from ..core.rules import Task
from .runtime import Runner

HINT_PROMPT = """You help an adult Chinese learner who does not know what to say next.
You get what their friend just said. Invent a simple, believable reply from the learner's side.
reply_en: that reply, one short sentence starting with "I", "We", "My", "Yes" or "No". Never repeat the friend's words as the reply.
reply_zh: the same reply in natural Simplified Chinese."""
HINT_INPUT = "Friend: {friend}"
HINT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reply_en", "reply_zh"],
               "properties": {"reply_en": {"type": "string"}, "reply_zh": {"type": "string"}}}
# Given the bare line, the model answers one like "What's your name?" as itself.
TRANSLATE_LINE_PROMPT = """You get one line from a chat between two other people. Translate it into natural Simplified Chinese.
Use natural spoken Mandarin word order with no spaces between Chinese characters. Keep the speaker and
listener straight. A question stays a question: never answer it."""
TRANSLATE_LINE_INPUT = "Line: {text}"
# Only for a line that says it: with the others, the name got into the Chinese.
KEEP_NAME = " The speaker's name is {name}: write it as {name}, in the same letters, never in Chinese characters."
TRANSLATE_LINE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["zh"],
                         "properties": {"zh": {"type": "string"}}}
SUMMARIZE_PROMPT = """You keep short notes on a voice chat between a friend (assistant) and an adult learner of English (user),
so the chat can go on once its old lines are dropped. You get the notes so far and the next lines.
notes: the updated notes, at most 60 words, plain English, about the learner in the third person: what was talked about,
what the learner said about their life, and the questions the friend already asked. Only what the lines say; add nothing."""
SUMMARIZE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["notes"],
                    "properties": {"notes": {"type": "string"}}}
SUMMARIZE_MOST_WORDS = 90


def hint(run: Runner, friend):
    a = run.ask(Task.HINT, HINT_PROMPT, HINT_INPUT.format(friend=friend), HINT_SCHEMA)
    return a["reply_zh"], a["reply_en"]


def translate_line(run: Runner, text, name):
    """`name` is the speaker's."""
    line = TRANSLATE_LINE_INPUT.format(text=text)
    if not re.search(rf"\b{re.escape(name)}\b", text):
        return run.ask(Task.TRANSLATE_LINE, TRANSLATE_LINE_PROMPT, line, TRANSLATE_LINE_SCHEMA)["zh"]
    return run.ask(Task.TRANSLATE_LINE, TRANSLATE_LINE_PROMPT + KEEP_NAME.format(name=name), line,
                   TRANSLATE_LINE_SCHEMA, valid=lambda a: name in a["zh"])["zh"]


def summarize(run: Runner, before, lines):
    said = [{"who": "friend" if m["role"] == "assistant" else "learner", "text": m["content"]} for m in lines]
    a = run.ask(Task.SUMMARIZE, SUMMARIZE_PROMPT, json.dumps({"notes": before, "lines": said}, ensure_ascii=False),
                SUMMARIZE_SCHEMA, max_tokens=160, valid=lambda a: 0 < len(a["notes"].split()) <= SUMMARIZE_MOST_WORDS)
    return a["notes"].strip()
