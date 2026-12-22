import re
from collections.abc import Iterator

from ..core.ports import Truncated
from ..core.rules import ErrorKind, Level, Slot, Task
from .runtime import Runner

PERSONA = """You are {name}, a little cat and a warm, curious friend of an adult Chinese learner of English.
{level}
Use plain conversational English only. No emoji, lists or Chinese.
Keep it short. Never correct or evaluate the learner's English."""
REPLY = """
Respond to the latest message in context. Answer their question first. Take short replies, typos and imperfect
grammar in stride. If they share a feeling, acknowledge it gently without assuming why.
Use one or two short sentences. Ask at most one simple question that begins with What, Why, How, Who or
Where. Vary your openings and avoid repeating questions.
Only if the meaning is genuinely unclear, ask about the specific unclear detail. Never blame hearing or audio.
An open question gets the learner talking, such as "What music do you like?"."""
TYPED = "The learner typed this message."
SPOKEN = "The last message is a voice transcript. Use context to resolve likely transcription errors."
LEVELS = {Level.BEGINNER: "The learner is a beginner. Use only the most common words. Every sentence has at most 7 words.",
          Level.INTERMEDIATE: "Use everyday words and sentences of at most 15 words.",
          Level.ADVANCED: "Use natural, varied English as with a fluent friend."}
PHRASES = """
The learner is practising the words and sentences below. When the talk allows, ask about a situation in their own life
where they would use one, so that they get to say it. Never say these sentences yourself.
- {}"""
FOCUS = """
In this chat, help the learner practise {}. When a follow-up fits, ask a question that naturally invites
it, such as "{}".
Never name or explain the grammar."""
FOCUS_ON = {
    ErrorKind.TENSE: ("the past tense", "What did you do last weekend?"),
    ErrorKind.AGREEMENT: ("talking about another person (he / she does)", "What does your sister do on weekends?"),
    ErrorKind.PLURAL: ("plurals", "How many friends came?"),
    ErrorKind.ARTICLE: ("a / an / the by describing a place or thing", "What did it look like?"),
    ErrorKind.VERB_FORM: ("verbs like want to, like to, enjoy", "What do you want to do this weekend?"),
    ErrorKind.PREPOSITION: ("in / on / at for time and place", "Where and when do you usually meet?")}
REMEMBERED = """
What you remember about the learner from earlier chats. Bring up one of them only when it fits the talk, as a friend
would; never list them, never ask what you already know.
- {}"""
KNOWN_AS = {Slot.JOB: "works as: {value}", Slot.CITY: "lives in: {value}", Slot.FAMILY: "family: {value}",
            Slot.HOBBY: "likes: {value}", Slot.GOAL: "working towards: {value}", Slot.EVENT: "event: {value}{date}"}
EARLIER = "\nEarlier in this chat (your notes): {}"
OPEN_INPUT = ("(Start: greet me briefly and ask one easy question about {subject}. Do not guess anything about me, "
              "and do not ask my name.)")
# Left to choose, the model asks the learner's name or how they are, chat after chat.
SUBJECTS = ("how my day is going", "what I like to eat", "how I spend my weekends", "music or films I like",
            "the weather where I am", "my work or studies", "how I slept last night", "a place I would like to visit",
            "how I stay healthy")
OPEN_ON_INPUT = ("(Start: today is {today}. Greet me briefly and ask one easy question about this, which I told you "
                 "before: {topic}. Add nothing else about my life.)")
EASIER = """Rewrite the given line in easy, natural English. Keep the meaning, speaker and topic.
Never invent details, feelings or reasons. Keep questions as questions. Never answer them.
Use common words. Split long sentences. Skip apologies about hearing. Return only the new line.
Example: What are your favorite activities when you have free time?
Rewrite: You have some free time. What do you like to do?"""
FALLBACK = "Could you tell me a little more?"


def persona(name, level, phrases, known=(), practise=None):
    system = PERSONA.format(name=name, level=LEVELS[level])
    if known:
        system += REMEMBERED.format("\n- ".join(map(known_line, known)))
    if practise:
        system += FOCUS.format(*FOCUS_ON[practise])
    if phrases:
        system += PHRASES.format("\n- ".join(phrases))
    return system


def with_notes(system, notes):
    return system + EARLIER.format(notes) if notes else system


def known_line(f):
    return KNOWN_AS[f.slot].format(value=f.value, date=f" on {f.date}" if f.date else "")


def open(run: Runner, system, topic=None, today="", turn=0) -> Iterator[str]:
    """`turn` counts the chats opened before on nothing known: each takes the next of SUBJECTS."""
    text = (OPEN_ON_INPUT.format(today=today, topic=known_line(topic)) if topic
            else OPEN_INPUT.format(subject=SUBJECTS[turn % len(SUBJECTS)]))
    return _spoken(run, Task.OPEN, system, [{"role": "user", "content": text}])


def reply(run: Runner, system, messages, *, voice: bool) -> Iterator[str]:
    system += REPLY + "\n" + (SPOKEN if voice else TYPED)
    return _spoken(run, Task.REPLY, system, messages)


def easier(run: Runner, line) -> Iterator[str]:
    message = {"role": "user", "content": f"Rewrite for a beginner. Use at most 6 words per sentence: {line}"}
    return _spoken(run, Task.EASIER, EASIER, [message])


def _spoken(run: Runner, task, system, messages):
    return sentences(cut_short(run.chat(task, [{"role": "system", "content": system}, *messages])))


def cut_short(pieces):
    """A reply is kept short by its token limit: one that reaches it still stands as far as it got."""
    try:
        yield from pieces
    except Truncated:
        pass


# A full stop after these ends no sentence: said apart, "Mr." would be spoken as a sentence on its own.
ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "st", "vs", "etc", "e.g", "i.e", "a.m", "p.m", "u.s"}


def sentences(pieces):
    """So speech can start early."""
    buf = ""
    for piece in pieces:
        buf += piece
        while end := sentence_end(buf):
            yield buf[:end].strip()
            buf = buf[end:]
    if buf.strip():
        yield buf.strip()


def sentence_end(text):
    for m in re.finditer(r"[.!?][\"')]*\s+", text):
        word = re.search(r"[\w.]*$", text[:m.start()]).group().lower()
        if text[m.start()] != "." or word not in ABBREVIATIONS:
            return m.end()
    return None
