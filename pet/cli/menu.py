from . import articles, screens, stats, ui
from .chat import Chat, confirm
from .drill import Drill
from ..core.ports import ModelError
from ..sessions.factory import Sessions
from ..sessions.memory import Remembering
from ..sessions.settings import LEVELS, MOST_PER_DAY, PER_DAY, SPEEDS, TIMINGS, VOICES, Setting
from ..texts import Common, Memory, Menu, Settings, Translate
from .translate import Translation


def choose(title, options, extra=(), cancel=True):
    numbered = {str(n): option for n, option in enumerate(options, 1)} | {k: (v, label) for k, v, label in extra}
    labels = {k: label for k, (_, label) in numbered.items()} | ({"esc": Common.back} if cancel else {})
    ui.show(screens.options_line(title, labels))
    while (k := ui.key()) not in numbered:
        if cancel and k == "esc":
            return None
    return numbered[k][0]


def apply_speed(setting: Setting, speaker):
    speaker.rate = setting.speech_rate()


def pick_deck(setting: Setting, first=False):
    ui.draw(screens.decks(setting.decks(), setting.load().deck, first))
    while True:
        answer = ui.line(Settings.deck_ask_first if first else Settings.deck_ask)
        if setting.pick_deck(answer) or (not answer and not first):
            return


def pick_voice(setting: Setting, first=False):
    silent = choose(Settings.voice_ask, [(v, Settings.voices[v]) for v in VOICES], cancel=not first)
    if silent is not None:
        setting.save(silent=silent)


def pick_per_day(setting: Setting):
    n = choose(Settings.per_day_pick, [*((n, Settings.per_day_option.format(n=n)) for n in PER_DAY),
                                       ("own", Settings.per_day_own)])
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
                  [(id, screens.model_label(kind, label)) for id, label in options])
    if not pick or pick == current:
        return
    switched = setting.switch_model(kind, pick)
    lines = screens.missing_models(switched.missing) if switched.missing else \
        [screens.leaving(switched.leaving)] if switched.leaving else []
    if lines:
        ui.show(*lines)
        ui.key("\n" + ui.keys(enter=Common.go_on))


def settings(setting: Setting, speaker, remembering: Remembering):
    while True:
        ui.draw(screens.settings(setting.view()))
        rows = 9 if setting.chosen else 7
        hint = ui.keys(**screens.settings_keys(rows))
        while (pick := ui.key(hint)) not in ("enter", "esc", "q", *map(str, range(1, rows + 1))):
            hint = ""
        if pick == "1":
            pick_deck(setting)
        elif pick == "2":
            pick_per_day(setting)
        elif pick == "3":
            if level := choose(Settings.chat_level, [(v, Settings.chat_levels[v]) for v in LEVELS]):
                setting.save(chat_level=level)
        elif pick == "4":
            if speed := choose(Settings.speed, [(v, Settings.speeds[v]) for v in SPEEDS]):
                setting.save(speed=speed)
        elif pick == "5":
            if timing := choose(Settings.correct, [(t, Settings.timings[t]) for t in TIMINGS]):
                setting.save(correct=timing)
        elif pick == "6":
            pick_voice(setting)
        elif pick == "7":
            memory(remembering)
        elif pick in ("8", "9") and setting.chosen:
            pick_model(setting, "llm" if pick == "8" else "asr")
        else:
            return
        apply_speed(setting, speaker)


def memory(remembering: Remembering):
    while True:
        facts, waiting = remembering.facts(), remembering.waiting()
        ui.draw(screens.memory_page(facts, waiting, remembering.mistakes()))
        k = ui.key(echo=False)
        if k.isdigit() and 1 <= int(k) <= len(facts):
            if ui.key(screens.forget_ask(facts[int(k) - 1]) + " " + ui.keys(y=Memory.yes, n=Memory.no)) == "y":
                remembering.forget(facts[int(k) - 1])
        elif k == "c" and waiting:
            confirm(remembering.confirm, waiting)
        elif k in ("esc", "q"):
            return


# Each name is also the Sitting method that runs it.
MENU = ("study", "test", "translate", "chat", "articles", "settings", "stats")


class Sitting:
    def __init__(self, sessions: Sessions, ear, speaker):
        self.sessions, self.ear, self.speaker = sessions, ear, speaker
        self.silent = sessions.silent()

    # An item returns True when it ended with something to read, so the menu waits for a key.

    def drill(self):
        return Drill(self.sessions, self.ear, self.speaker, self.silent)

    def study(self):
        self.drill().study()
        return False

    def test(self):
        return self.drill().test()

    def translate(self):
        to = choose(Translate.direction, [(d, Translate.directions[d]) for d in ("en", "zh")])
        if not to:
            return False
        return Translation(self.sessions, self.ear, self.speaker, self.silent).run(to_english=to == "en")

    def chat(self):
        Chat(self.sessions, self.ear, self.speaker).run()
        return True

    def articles(self):
        articles.run(self.sessions, self.speaker)
        return False

    def settings(self):
        settings(self.sessions.setting(), self.speaker, self.sessions.remembering())
        self.silent = self.sessions.silent()
        return False

    def stats(self):
        stats.show(self.sessions, self.drill)
        return False


def menu(sessions: Sessions, silent):
    ui.draw(screens.main_menu(sessions.today(MENU, silent)))
    return ui.key(Menu.pick)


def loading():
    ui.show(Common.loading)


def run(sessions: Sessions, ear, speaker):
    try:
        setting = sessions.setting()
        if leaving := setting.leaving():
            ui.show(*map(screens.leaving, leaving))  # before anything is sent
            ui.key("\n" + ui.keys(enter=Common.go_on))
        if sessions.first_run():
            pick_deck(setting, first=True)
            pick_voice(setting, first=True)
        apply_speed(setting, speaker)
        sitting = Sitting(sessions, ear, speaker)
        items = {str(n): name for n, name in enumerate(MENU, 1)}
        while (pick := menu(sessions, sitting.silent)) != "q":
            if pick == "enter" and (step := sessions.today(MENU, sitting.silent).next):
                pick = str(MENU.index(step) + 1)
            if pick == "m":
                sitting.silent = not sitting.silent
                continue
            if pick not in items:
                continue
            try:
                if not getattr(sitting, items[pick])():
                    continue
            except ModelError:
                speaker.stop()
                ui.bad(Common.no_model)
            ui.key("\n" + ui.keys(enter=Common.to_menu))
    except (KeyboardInterrupt, EOFError):
        ui.show("")
    finally:
        speaker.stop()
    ui.show(Common.goodbye)
