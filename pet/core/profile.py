import datetime as dt
from dataclasses import dataclass, replace

from .clock import Clock
from .rules import SINGLE_SLOTS, DecisionKind, FactStatus, Slot
from .text import words

STALE_DAYS = 90  # unmentioned this long, a fact is kept but no longer brought up
EVENT_DAYS = 30  # an undated event; a dated one is over the day after its date
BROUGHT_UP = (Slot.EVENT, Slot.JOB, Slot.CITY, Slot.GOAL, Slot.FAMILY, Slot.HOBBY)  # what is coming, then who
NOT_CONTENT = {"a", "an", "the", "my", "to", "in", "at", "of", "for", "and", "as", "job", "work", "working", "do",
               "doing", "go", "going", "like", "likes", "liking", "love", "loves", "have", "has", "is", "am", "be"}


@dataclass(frozen=True)
class Observation:
    id: int
    at: dt.datetime
    slot: Slot
    value: str
    status: FactStatus
    date: str = ""
    quote: str = ""
    turn_id: int | None = None


@dataclass(frozen=True)
class Decision:
    kind: DecisionKind
    observation_id: int | None = None
    slot: Slot | str = ""
    value: str = ""


@dataclass(frozen=True)
class Fact:
    slot: Slot
    value: str
    since: dt.datetime
    last: dt.datetime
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
    return bool(short) and all(any(w == s or min(len(s), len(w)) >= 3 and (w.startswith(s) or s.startswith(w))
                                   for w in long) for s in short)


def answer(proposal: Proposal, yes: bool) -> Decision:
    return Decision(DecisionKind.YES if yes else DecisionKind.NO, proposal.observation.id)


def merge(observations, decisions):
    """The facts as they stand and the changes waiting for the learner: rebuilt from the logs each time.
    Learning something new needs no question; ending or replacing what is known does."""
    answers = {d.observation_id: d.kind for d in decisions if d.kind in (DecisionKind.YES, DecisionKind.NO)}
    forgotten = [(d.slot, d.value) for d in decisions if d.kind == DecisionKind.FORGET]
    facts, waiting = [], {}

    def forgot(slot, value):
        return any(s == slot and same_thing(v, value) for s, v in forgotten)

    def find(o):
        return next((f for f in facts if f.slot == o.slot and same_thing(f.value, o.value)), None)

    # Forgetting takes a fact away at the end, not its history: what it replaced stays replaced.
    for o in sorted(observations, key=lambda o: o.id):
        known = find(o)
        if o.status == FactStatus.NOW and known:
            facts[facts.index(known)] = replace(known, last=o.at, times=known.times + 1, date=o.date or known.date)
            continue
        held = next((f for f in facts if f.slot == o.slot and not forgot(f.slot, f.value)), None) \
            if o.slot in SINGLE_SLOTS else None
        changes = known if o.status == FactStatus.ENDED else held
        if o.status == FactStatus.ENDED and not known:
            continue
        if changes is None:
            facts.append(Fact(o.slot, o.value, o.at, o.at, 1, o.date, o.quote, o.id))
            continue
        change = (o.slot, key(changes.value), o.status, key(o.value))
        said = answers.get(o.id)
        if said is None:
            waiting[change] = Proposal(o, changes)
            continue
        waiting.pop(change, None)  # the same change said twice in a chat is asked once and answered for both
        if said == DecisionKind.YES:
            facts.remove(changes)
            if o.status == FactStatus.NOW:
                facts.append(Fact(o.slot, o.value, o.at, o.at, 1, o.date, o.quote, o.id))
    facts = [f for f in facts if not forgot(f.slot, f.value)]
    held_now = {f.observation_id: f for f in facts}
    pending = [replace(p, fact=held_now[p.fact.observation_id]) for p in waiting.values()
               if p.fact.observation_id in held_now and not forgot(p.observation.slot, p.observation.value)]
    return facts, pending


def current(facts, clock: Clock):
    """The facts worth bringing up today, the most pressing first: what is coming, then who the learner is."""
    today = clock.day()

    def age(at):
        return (today - clock.day(at)).days

    def live(f):
        if f.slot != Slot.EVENT:
            return age(f.last) <= STALE_DAYS
        if f.date:
            return dt.date.fromisoformat(f.date) >= today - dt.timedelta(days=1)
        return age(f.last) <= EVENT_DAYS

    return ordered(f for f in facts if live(f))


def ordered(facts):
    return sorted(facts, key=lambda f: (BROUGHT_UP.index(f.slot), not f.date, f.date, -f.times, f.since))
