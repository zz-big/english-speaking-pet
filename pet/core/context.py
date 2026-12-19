import re

from .text import CHINESE, contains

CJK = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")
PER_MESSAGE = 4  # the chat template's own tokens around each message

# Each model slot holds 8,192 tokens; the talk sent with a reply stays far below that so replies start fast.
CHAT_WINDOW = 1200
KEEP_LINES = 6
GLOSSARY = 300
LEARNER_CARD = 300


def tokens(text):
    """Chinese takes about a token a character, English about one per four."""
    cjk = len(CJK.findall(text))
    return cjk + (len(text) - cjk + 3) // 4


def tokens_of(messages):
    return sum(tokens(m["content"]) + PER_MESSAGE for m in messages)


def to_fold(messages, window=CHAT_WINDOW, keep=KEEP_LINES):
    """How many of the oldest lines go into the notes: none while the talk fits, then all but the newest half."""
    if tokens_of(messages) <= window:
        return 0
    i = len(messages)
    while i > 0 and (len(messages) - i < keep or tokens_of(messages[i - 1:]) <= window // 2):
        i -= 1
    return i


def fit(messages, window=CHAT_WINDOW):
    """The newest lines that fit, at least the last one: used while the notes are still being written."""
    i = len(messages) - 1
    while i > 0 and tokens_of(messages[i - 1:]) <= window:
        i -= 1
    return messages[max(i, 0):]


def card(facts, budget=LEARNER_CARD):
    """The facts already in order of importance, as many as the budget holds."""
    chosen, used = [], 0
    for f in facts:
        used += tokens(f.value) + 6
        if used > budget:
            break
        chosen.append(f)
    return chosen


def glossary_for(source, terms, budget=GLOSSARY):
    """Only the terms this paragraph uses, the earliest found first, as many as the budget holds."""
    chosen, used = [], 0
    for t in terms:
        if not (t.source in source if CHINESE.search(t.source) else contains(source, t.source)):
            continue
        cost = tokens(t.source) + tokens(t.target) + PER_MESSAGE
        if used + cost > budget:
            break
        chosen.append(t)
        used += cost
    return chosen
