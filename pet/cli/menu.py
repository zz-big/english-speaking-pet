from functools import partial

from . import articles, screens, stats, ui
from .chat import Chat, confirm
from .drill import Drill
from ..core.ports import ModelError
from ..core.rules import DayStep, Language
from ..sessions.factory import Sessions
from ..sessions.memory import Memories
from ..sessions.settings import LEVELS, MOST_PER_DAY, PER_DAY, SPEEDS, TIMINGS, VOICES, Setting
from ..texts import Common, Memory, Menu, Settings, Translate
from .translate import Translation


def choose(title, options, current=None, cancel=True):
    values, labels = [v for v, _ in options], [label for _, label in options]
    now = values.index(current) if current in values else None
    at = now or 0
    while True:
        k, at = ui.pick(partial(screens.options, title, labels, now, cancel), len(values), at)
        if k == "enter":
            return values[at]
        if cancel and k == "esc":
            return None


def apply_speed(setting: Setting, speaker):
    speaker.rate = setting.speech_rate()


def pick_deck(setting: Setting, first=False):
    groups, current = setting.decks(), setting.load().deck
    ids = [d.id for _, group in groups for d in group]
    at = ids.index(current) if current in ids else 0
    while True:
        k, at = ui.pick(partial(screens.decks, groups, current, first), len(ids), at)
        if k == "enter":
            setting.pick_deck(ids[at])
            return
        if not first and k == "esc":
            return


def pick_voice(setting: Setting, first=False):
    silent = choose(Settings.voice_ask, [(v, Settings.voices[v]) for v in VOICES],
                    None if first else setting.load().silent, cancel=not first)
    if silent is not None:
        setting.save(silent=silent)


def pick_per_day(setting: Setting):
    now = str(setting.load().new_per_day)
    n = choose(Settings.per_day_pick, [*((n, Settings.per_day_option.format(n=n)) for n in PER_DAY),
                                       ("own", Settings.per_day_own)], now if now in PER_DAY else "own")
    if n is None:
        return
    while n == "own":
        answer = ui.line(screens.per_day_ask(MOST_PER_DAY))
        if not answer:
            return
        n = setting.per_day(answer) or "own"
    setting.save(new_per_day=int(n))


def pick_model(setting: Setting, kind):
    options, current = setting.models(kind)
    pick = choose(Settings.llm if kind == "llm" else Settings.asr,
                  [(id, screens.model_label(kind, label)) for id, label in options], current)
    if not pick or pick == current:
        return
    switched = setting.switch_model(kind, pick)
    lines = screens.missing_models(switched.missing) if switched.missing else \
        [screens.leaving(switched.leaving)] if switched.leaving else []
    if lines:
        ui.show(*lines)
        ui.press({"enter": Common.go_on}, gap=True)


def settings(setting: Setting, speaker, memories: Memories):
    at = 0
    while True:
        view, s = setting.view(), setting.load()
        names = [name for name, _, _ in screens.settings_rows(view)]
        k, at = ui.pick(partial(screens.settings, view), len(names), at)
        if k == "esc":
            return
        if k != "enter":
            continue
        pick = names[at]
        if pick == "deck":
            pick_deck(setting)
        elif pick == "per_day":
            pick_per_day(setting)
        elif pick == "chat_level":
            if level := choose(Settings.chat_level, [(v, Settings.chat_levels[v]) for v in LEVELS], s.chat_level):
                setting.save(chat_level=level)
        elif pick == "speed":
            if speed := choose(Settings.speed, [(v, Settings.speeds[v]) for v in SPEEDS], s.speed):
                setting.save(speed=speed)
        elif pick == "correct":
            if timing := choose(Settings.correct, [(t, Settings.timings[t]) for t in TIMINGS], s.correct):
                setting.save(correct=timing)
        elif pick == "voice":
            pick_voice(setting)
        elif pick == "memory":
            memory(memories)
        else:
            pick_model(setting, pick)
        apply_speed(setting, speaker)


def memory(memories: Memories):
    at = 0
    while True:
        facts, waiting, mistakes = memories.facts(), memories.waiting(), memories.mistakes()
        at = min(at, max(0, len(facts) - 1))
        k, at = ui.pick(partial(screens.memory_page, facts, waiting, mistakes), len(facts) + bool(waiting), at)
        if k == "enter" and at < len(facts):
            if ui.press({"esc": Common.cancel, "forget": Memory.forget}, screens.forget_ask(facts[at]) + "  ") \
                    == "forget":
                memories.forget(facts[at])
        elif k == "enter" and waiting:
            confirm(memories.confirm, waiting)
        elif k == "esc":
            return


# Each name is also the Sitting method that runs it.
MENU = (*DayStep, "articles", "settings", "stats")
ROWS = (*MENU, "voice", "quit")


class Sitting:
    def __init__(self, sessions: Sessions, ear, speaker):
        self.sessions, self.ear, self.speaker = sessions, ear, speaker
        self.silent = sessions.silent()

    # An item returns True when it ended with something to read, so the menu waits for a key.

    def go(self, pick):
        """Runs one item and returns the day's step to run straight after it, if the learner goes on."""
        try:
            ended = getattr(self, pick)()
        except ModelError:
            self.speaker.stop()
            ui.bad(Common.no_model)
            ended = True
        if isinstance(ended, DayStep) or not ended:
            return ended or None
        ahead = None
        if pick in DayStep:
            v = self.sessions.today(MENU, self.silent)
            ahead = self.ahead(pick, v)
            if not v.next:
                ui.show("", Menu.day_done)
        k = ui.press(screens.step_keys(ahead), gap=True)
        return ahead.next if ahead and k == "enter" else None

    def ahead(self, after, v=None):
        """The day's next step, unless it is the one just left, which then still has something to do."""
        v = v or self.sessions.today(MENU, self.silent)
        return v if v.next and v.next != after else None

    def drill(self):
        return Drill(self.sessions, self.ear, self.speaker, self.silent)

    def study(self):
        return self.drill().study(lambda: self.ahead(DayStep.STUDY))

    def test(self):
        return self.drill().test()

    def translate(self):
        to = choose(Translate.direction, [(d, Translate.directions[d]) for d in Language])
        if not to:
            return False
        return Translation(self.sessions, self.ear, self.speaker, self.silent).run(to_english=to == Language.ENGLISH)

    def chat(self):
        Chat(self.sessions, self.ear, self.speaker).run()
        return True

    def articles(self):
        articles.run(self.sessions, self.speaker)
        return False

    def settings(self):
        settings(self.sessions.setting(), self.speaker, self.sessions.memories())
        self.silent = self.sessions.silent()
        return False

    def stats(self):
        stats.show(self.sessions, self.drill)
        return False


def menu(sessions: Sessions, silent):
    v = sessions.today(MENU, silent)
    k, at = ui.pick(partial(screens.main_menu, v), len(ROWS), MENU.index(v.next) if v.next else 0)
    if k == "esc":
        return "quit" if ui.press({"quit": Menu.quit, "esc": Common.cancel}, Menu.quit_ask + "  ") == "quit" else k
    return ROWS[at] if k == "enter" else k


def loading():
    ui.show(Common.loading)


def run(sessions: Sessions, ear, speaker):
    try:
        setting = sessions.setting()
        if leaving := setting.leaving():
            ui.show(*map(screens.leaving, leaving))  # before anything is sent
            ui.press({"enter": Common.go_on}, gap=True)
        if sessions.first_run():
            pick_deck(setting, first=True)
            pick_voice(setting, first=True)
        apply_speed(setting, speaker)
        sitting = Sitting(sessions, ear, speaker)
        while (pick := menu(sessions, sitting.silent)) != "quit":
            if pick == "voice":
                sitting.silent = not sitting.silent
                continue
            while pick in MENU:
                pick = sitting.go(pick)
    except (KeyboardInterrupt, EOFError):
        ui.show("")
    finally:
        speaker.stop()
    ui.show(Common.goodbye)
