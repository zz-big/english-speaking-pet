from . import views
from .page import Page
from ..sessions.memory import Memories
from ..sessions.settings import LEVELS, MOST_MINUTES, MOST_PER_DAY, PER_DAY, REMINDERS, SPEEDS, TIMINGS, Setting
from ..texts import Errors, Settings


def choose(page: Page, title, options, current=None):
    page.show(views.choices(title, options, current))
    a = page.wait("pick", "back")
    return a.value if a.name == "pick" else None


def pick_deck(page: Page, setting: Setting, first=False):
    page.show(views.decks(setting.decks(), setting.load().deck, first))
    while (a := page.wait("pick", "back")).name != "pick":
        if not first:
            return
    setting.pick_deck(a.value)


def pick_voice(page: Page, setting: Setting, first=False):
    page.show(views.voice_choices(None if first else setting.load().silent))
    while (a := page.wait("pick", "back")).name != "pick":
        if not first:
            return
    setting.save(silent=bool(a.value))


def pick_per_day(page: Page, setting: Setting):
    now = str(setting.load().new_per_day)
    n = choose(page, Settings.per_day_pick, [*((n, Settings.per_day_option.format(n=n)) for n in PER_DAY),
                                             ("own", Settings.per_day_own)], now if now in PER_DAY else "own")
    while n == "own":
        page.show(views.ask(Settings.per_day_pick, Settings.per_day_range.format(most=MOST_PER_DAY), now))
        a = page.wait("answer", "back")
        if a.name == "back" or not a.value.strip():
            return
        n = setting.per_day(a.value) or "own"
    if n is not None:
        setting.save(new_per_day=int(n))


def pick_remind(page: Page, setting: Setting):
    now = setting.load().remind_every
    options = [*((m, Settings.reminds[m]) for m in REMINDERS), ("own", Settings.remind_own)]
    every = choose(page, Settings.remind, options, now if now in REMINDERS else "own")
    while every == "own":
        page.show(views.ask(Settings.remind, Settings.remind_range.format(most=MOST_MINUTES), str(now)))
        a = page.wait("answer", "back")
        if a.name == "back" or not a.value.strip():
            return
        every = setting.remind_every(a.value) or "own"
    if every is not None:
        setting.save(remind_every=int(every))


def pick_model(page: Page, setting: Setting, kind):
    options, current = setting.models(kind)
    pick = choose(page, Settings.llm if kind == "llm" else Settings.asr,
                  [(id, views.model_label(kind, label)) for id, label in options], current)
    if not pick or pick == current:
        return
    switched = setting.switch_model(kind, pick)
    if switched.missing:
        page.note(Errors.no_models.format(files="\n".join(switched.missing)), "bad")
    elif switched.leaving:
        page.note(views.leaving(switched.leaving))


def settings(page: Page, setting: Setting, speaker, memories: Memories):
    while True:
        s = setting.load()
        page.show(views.settings(setting.view()))
        pick = page.wait("pick").value
        if pick == "deck":
            pick_deck(page, setting)
        elif pick == "per_day":
            pick_per_day(page, setting)
        elif pick == "chat_level":
            if level := choose(page, Settings.chat_level, [(v, Settings.chat_levels[v]) for v in LEVELS],
                               s.chat_level):
                setting.save(chat_level=level)
        elif pick == "speed":
            if speed := choose(page, Settings.speed, [(v, Settings.speeds[v]) for v in SPEEDS], s.speed):
                setting.save(speed=speed)
        elif pick == "correct":
            if timing := choose(page, Settings.correct, [(t, Settings.timings[t]) for t in TIMINGS], s.correct):
                setting.save(correct=timing)
        elif pick == "voice":
            pick_voice(page, setting)
        elif pick == "memory":
            memory(page, memories)
        elif pick == "remind":
            pick_remind(page, setting)
        else:
            pick_model(page, setting, pick)
        speaker.rate = setting.speech_rate()


def memory(page: Page, memories: Memories):
    while True:
        facts, waiting = memories.facts(), memories.waiting()
        page.show(views.memory(facts, waiting, memories.mistakes()))
        if (a := page.wait("pick", "back")).name == "back":
            return
        if a.value == "waiting":
            confirm(page, memories.confirm, waiting)
            continue
        page.show(views.forget_ask(facts[a.value]))
        if page.wait("forget", "back").name == "forget":
            memories.forget(facts[a.value])


def confirm(page: Page, answer, waiting):
    """Yes or no for each change; Esc leaves the rest for later."""
    for p in waiting:
        page.show(views.confirm_change(p))
        if (a := page.wait("answer", "back")).name == "back":
            return
        answer(p, a.value)

