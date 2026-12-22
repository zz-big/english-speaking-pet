import datetime as dt

from .model import Today
from .profile import same_thing
from .rules import DayStep, ErrorKind, Step, path
from .text import CHINESE, words

TRANSLATIONS = 10
CHAT_LINES = 5  # said or typed, for the day's chat to be done
MISSED_MOST = 3  # of a round of translations, the rest new
CHAT_TARGETS = 5
FOCUS_AFTER = 2  # times in the last 30 days before a kind of mistake is practised on purpose
TOPIC_GAP = 3  # chats before the same thing about the learner opens one again
CATCH_UP_DAYS, CATCH_UP_LINES = 7, 20  # how far back a chat closed before its end is still gone through
EARLIER_DAYS = 30  # how far back a line the learner said can open a chat
SAME_CHAT = dt.timedelta(hours=1)  # lines this near are taken to be about the same things
TELLING = range(5, 41)  # words: a shorter line says too little to ask about
ABOUT_ME = {"i", "my", "me", "we", "our"}
# A friend does not greet with these, and memory keeps none of them. By word, so some harmless lines are lost too.
SENSITIVE = {
    "sick", "ill", "illness", "disease", "pain", "hurt", "hurts", "ache", "headache", "stomach", "fever", "hospital",
    "doctor", "medicine", "pill", "pills", "surgery", "operation", "cancer", "covid", "pregnant", "weight", "fat",
    "sad", "cry", "cried", "crying", "depressed", "depression", "anxious", "anxiety", "lonely", "angry", "hate",
    "afraid", "scared", "stress", "stressed", "die", "died", "dead", "death", "kill", "suicide", "funeral",
    "divorce", "divorced", "boyfriend", "girlfriend", "ex", "affair", "sex", "gay", "lesbian", "marriage",
    "salary", "income", "debt", "loan", "money", "fired", "unemployed", "lawsuit", "police", "prison",
    "god", "church", "religion", "religious", "buddhist", "christian", "muslim", "politics", "political",
    "government", "president", "war", "drunk", "drug", "drugs"}
# What a chat can steer towards
FOCUSABLE = (ErrorKind.TENSE, ErrorKind.AGREEMENT, ErrorKind.PLURAL, ErrorKind.ARTICLE, ErrorKind.VERB_FORM,
             ErrorKind.PREPOSITION)


def first(*groups, n, key=lambda x: x):
    """The first n of the groups in turn, each thing once."""
    seen, chosen = set(), []
    for group in groups:
        for x in group:
            if key(x) not in seen and len(chosen) < n:
                seen.add(key(x))
                chosen.append(x)
    return chosen


def new_today(per_day, learned):
    """New entries still to learn today: none once the day's goal is met."""
    return max(0, per_day - learned)


def to_say(due, never_said):
    """What practice asks to say aloud: due first, then never said; a word is said only in chat."""
    return tuple(i for i in (*due, *never_said) if Step.SAY in path(i.kind))


def translations(missed, weak, filler, n):
    """A few sentences translated wrongly on an earlier day, then sentences of words about to be forgotten, then
    any; one sentence of each word."""
    return first(missed[:MISSED_MOST], weak, filler, n=n, key=lambda s: s.entry_id)


def chat_targets(to_say, at_risk, recent, n=CHAT_TARGETS):
    """Entry ids: due to be said aloud, then about to be forgotten, then just learned."""
    return first(to_say, at_risk, recent, n=n)


def focus_kind(kinds):
    """The most frequent kind of mistake a chat can steer towards, if it is frequent enough."""
    return next((k for k, n in kinds if k in FOCUSABLE and n >= FOCUS_AFTER), None)


def topic(facts, recent):
    """What to open the chat with: the first fact still in use that the last chats did not open with.
    `facts` come most pressing first (core.profile.current); `recent` are (slot, value), the latest first."""
    return next((f for f in facts if not any(s == f.slot and same_thing(v, f.value) for s, v in recent[:TOPIC_GAP])),
                None)


def earlier_line(lines, opened, forgotten=()):
    """What the learner said before to open a chat with: the latest line that tells something and opened none yet,
    away from the chats the last openings took up. `lines` and `opened` (turn ids, None for another opening) come
    latest first; `forgotten` are values the learner had forgotten."""
    recent = [x.at for x in lines if x.turn_id in opened[:TOPIC_GAP]]
    return next((x for x in lines if x.turn_id not in opened and tells(x.text)
                 and not any(abs(x.at - at) < SAME_CHAT for at in recent)
                 and not any(same_thing(value, x.text) for value in forgotten)), None)


def tells(text):
    """Whether a line says something about the learner that a friend could bring up again."""
    said = words(text)
    return (len(said) in TELLING and "?" not in text and not CHINESE.search(text) and not SENSITIVE.intersection(said)
            and bool(ABOUT_ME.intersection(said)) and said[:4] != ["i", "do", "not", "know"])


def next_step(today: Today, silent, translated, chatted):
    if today.new or today.recall_zh:
        return DayStep.STUDY
    if today.tests(silent):
        return DayStep.TEST
    if translated < TRANSLATIONS:
        return DayStep.TRANSLATE
    if chatted < CHAT_LINES:
        return DayStep.CHAT
    return None
