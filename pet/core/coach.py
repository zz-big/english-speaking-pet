from .model import Today

TRANSLATIONS = 10
CHAT_TARGETS = 5
FOCUS_AFTER = 2  # times in the last 30 days before a kind of mistake is practised on purpose
FOCUSABLE = ("tense", "agreement", "plural", "article", "verb_form", "preposition")  # a chat can steer towards these


def first(*groups, n, key=lambda x: x):
    """The first n of the groups in turn, each thing once."""
    seen, chosen = set(), []
    for group in groups:
        for x in group:
            if key(x) not in seen and len(chosen) < n:
                seen.add(key(x))
                chosen.append(x)
    return chosen


def translations(missed, weak, filler, n):
    """Sentences translated wrongly last time, then sentences of words about to be forgotten, then any."""
    return first(missed, weak, filler, n=n, key=lambda s: s.en.lower())


def chat_targets(to_say, at_risk, recent, n=CHAT_TARGETS):
    """Entry ids: due to be said aloud, then about to be forgotten, then just learned."""
    return first(to_say, at_risk, recent, n=n)


def focus_kind(kinds):
    """The most frequent kind of mistake a chat can steer towards, if it is frequent enough."""
    return next((k for k, n in kinds if k in FOCUSABLE and n >= FOCUS_AFTER), None)


def next_step(today: Today, silent, translated, chatted):
    if today.new or today.recall_zh:
        return "study"
    if today.tests(silent):
        return "test"
    if translated < TRANSLATIONS:
        return "translate"
    if not chatted:
        return "chat"
    return None
