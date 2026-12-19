import datetime as dt
from dataclasses import dataclass, replace

from .rules import ENDED, NOW, SINGLE_SLOTS
from .text import words

STALE_DAYS = 90  # unmentioned this long, a fact is kept but no longer brought up
EVENT_DAYS = 30  # an undated event; a dated one is over the day after its date
NOT_CONTENT = {"a", "an", "the", "my", "to", "in", "at", "of", "for", "and", "as", "job", "work", "working", "do",
               "doing", "go", "going", "like", "likes", "liking", "love", "loves", "have", "has", "is", "am", "be"}


@dataclass(frozen=True)
class Observation:
    id: int
    at: str
    slot: str
    value: str
    status: str
    date: str = ""
    quote: str = ""
    turn_id: int | None = None


@dataclass(frozen=True)
class Decision:
    kind: str
    observation_id: int | None = None
    slot: str = ""
    value: str = ""


@dataclass(frozen=True)
class Fact:
    slot: str
    value: str
    since: str
    last: str
    times: int
    date: str = ""
    quote: str = ""
    observation_id: int = 0


@dataclass(frozen=True)
class Proposal:
    observation: Observation
    fact: Fact  # the fact it would replace (a new value in a single slot) or end


def key(value):
    return " ".join(w for w in words(value) if w not in NOT_CONTENT) or " ".join(words(value))


def same_thing(a, b):
    """Every content word of the shorter value starts a word of the longer one: cook / cooking, interview / job
    interview."""
    wa, wb = key(a).split(), key(b).split()
    short, long = sorted((wa, wb), key=len)
    return bool(short) and all(any(w.startswith(s) or s.startswith(w) for w in long if min(len(s), len(w)) >= 3)
                               for s in short)


def merge(observations, decisions):
    """The facts as they stand and the changes waiting for the learner: rebuilt from the logs each time.
    Learning something new needs no question; ending or replacing what is known does."""
    answers = {d.observation_id: d.kind for d in decisions if d.kind in ("yes", "no")}
    forgotten = [(d.slot, d.value) for d in decisions if d.kind == "forget"]
    facts, waiting = [], {}

    def find(o):
        return next((f for f in facts if f.slot == o.slot and same_thing(f.value, o.value)), None)

    for o in sorted(observations, key=lambda o: o.id):
        if any(s == o.slot and same_thing(v, o.value) for s, v in forgotten):
            continue
        known = find(o)
        if o.status == NOW and known:
            facts[facts.index(known)] = replace(known, last=o.at, times=known.times + 1, date=o.date or known.date)
            continue
        held = next((f for f in facts if f.slot == o.slot), None) if o.slot in SINGLE_SLOTS else None
        changes = known if o.status == ENDED else held
        if o.status == ENDED and not known:
            continue
        if changes is None:
            facts.append(Fact(o.slot, o.value, o.at, o.at, 1, o.date, o.quote, o.id))
            continue
        answer = answers.get(o.id)
        if answer == "yes":
            facts.remove(changes)
            if o.status == NOW:
                facts.append(Fact(o.slot, o.value, o.at, o.at, 1, o.date, o.quote, o.id))
        elif answer is None:
            waiting[(o.slot, key(changes.value), o.status, key(o.value))] = Proposal(o, changes)
    held_now = {f.observation_id: f for f in facts}
    pending = [replace(p, fact=held_now[p.fact.observation_id]) for p in waiting.values()
               if p.fact.observation_id in held_now]
    return facts, pending


def current(facts, today: dt.date):
    """The facts worth bringing up today, the most pressing first: what is coming, then who the learner is."""
    def age(at):
        return (today - dt.datetime.fromisoformat(at).date()).days

    def live(f):
        if f.slot != "event":
            return age(f.last) <= STALE_DAYS
        if f.date:
            return dt.date.fromisoformat(f.date) >= today - dt.timedelta(days=1)
        return age(f.last) <= EVENT_DAYS

    return ordered(f for f in facts if live(f))


def ordered(facts):
    rank = {"event": 0, "job": 1, "city": 2, "goal": 3, "family": 4, "hobby": 5}
    return sorted(facts, key=lambda f: (rank[f.slot], not f.date, f.date, -f.times, f.since))
