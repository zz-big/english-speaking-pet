from .core.profile import Proposal
from .core.rules import DayStep, FactStatus, Language, ModelKind, Step, Strength
from .sessions.rounds import RoundKind, RoundView
from .sessions.views import MenuView, StatsView
from .texts import Articles, Chat, Drill, Errors, Exercises, Memory, Menu, Settings, Stats

EXERCISE_TITLES = {  # when learning, when reviewing
    Step.FLASH: (Exercises.study, Exercises.study_review), Step.CHOOSE: (Exercises.choose, ""),
    Step.ORDER: (Exercises.order, ""), Step.FILL: (Exercises.fill, Exercises.fill_review),
    Step.SAY: (Exercises.say_learn, Exercises.say)}


def round_title(v: RoundView):
    if v.kind == RoundKind.ONE:
        return Drill.one
    learn, review = EXERCISE_TITLES[v.step]
    return learn if v.kind in (RoundKind.LEARN, RoundKind.STUDY) else review


def to_study(v: MenuView):
    return Menu.joiner.join(text.format(n=n) for n, text in ((v.new, Menu.new), (v.due, Menu.review)) if n)


def to_test(v: MenuView):
    return Menu.joiner.join(text.format(n=n) for n, text in ((v.tests, Menu.tests), (v.to_say, Menu.to_say)) if n)


def next_step(step, v: MenuView):
    note = {DayStep.STUDY: to_study, DayStep.TEST: to_test}.get(step, lambda _: "")(v)
    return Menu.next_step.format(step=getattr(Menu, step)) + (Menu.next_note.format(note=note) if note else "")


def pasted(parts):
    """What a text pasted will be saved as."""
    title, lang, paragraphs = parts
    size = sum(len(p.split()) if lang == Language.ENGLISH else len(p) for p in paragraphs)
    return Articles.pasted.format(title=title, lang=Articles.langs[lang], n=len(paragraphs),
                                  size=Articles.sizes[lang].format(n=size))


def hint(zh, en):
    """Only the first English words, so the learner still builds the reply."""
    return [Chat.could_say.format(zh=zh), Chat.opening.format(words=" ".join(en.split()[:3]))]


def day_plan(s: StatsView):
    if not (s.due or s.new):
        return Stats.all_done
    return Stats.plan.format(due=s.due, new=s.new, minutes=max(1, round(s.minutes)))


def deck_left(s: StatsView):
    return Stats.days_left.format(per_day=s.per_day, days=s.days) if s.days else Stats.deck_finished


def leaving(w):
    what = Errors.sent_voice if w.kind == ModelKind.ASR else Errors.sent_text
    return Errors.leaves_computer.format(what=what, host=w.host)


def model_label(kind, label):
    return label or (Settings.builtin_llm if kind == ModelKind.LLM else Settings.builtin_asr)


def fact_line(f):
    return Memory.fact.format(slot=Memory.slots[f.slot], value=f.value,
                              date=Memory.on.format(date=f.date) if f.date else "")


def learned(facts):
    return Memory.learned.format(list=Memory.joiner.join(fact_line(f) for f in facts))


def memory_ask(p: Proposal):
    if p.observation.status == FactStatus.ENDED:
        return Memory.end_ask.format(old=p.fact.value)
    return Memory.replace_ask.format(slot=Memory.slots[p.fact.slot], new=p.observation.value, old=p.fact.value)


def memory_in_short(s: StatsView):
    n, strong, fading = sum(s.memory.values()), s.memory[Strength.STRONG], s.memory[Strength.FADING]
    if not n:
        return Stats.plain_none
    return Stats.plain.format(n=n, strong=strong, fading=fading) if fading else \
        Stats.plain_steady.format(n=n, strong=strong)
