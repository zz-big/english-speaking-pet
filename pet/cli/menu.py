"""The main menu and settings in the terminal; the sessions (pet/sessions/settings.py, today.py) do the rest."""
from . import articles, screens, stats, ui
from .chat import Chat
from .drill import Drill
from ..core.ports import ModelError
from ..sessions.factory import Sessions
from ..sessions.settings import LEVELS, MOST_PER_DAY, PER_DAY, SPEEDS, TIMINGS, VOICES, Setting
from ..texts import Add, Common, Menu, Settings, Translate
from .translate import Translation


def choose(title, options, extra=(), cancel=True):
    """Ask for one of `options`, a list of (value, label) pairs numbered from 1, or of `extra`, (key, value, label)
    triples shown after them; return the value, or None when the learner leaves with Esc (only if `cancel`)."""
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
    """Every deck on one screen under its goal; the learner types its number. An empty answer keeps the deck,
    except the first time, when there is none to keep."""
    ui.draw(screens.decks(setting.decks(), setting.load().deck, first))
    while True:
        answer = ui.line(Settings.deck_ask_first if first else Settings.deck_ask)
        if setting.pick_deck(answer) or (not answer and not first):
            return


def pick_voice(setting: Setting, first=False):
    """Whether practice speaks and asks the learner to speak by default; m in the menu changes it for one sitting."""
    silent = choose(Settings.voice_ask, [(v, Settings.voices[v]) for v in VOICES], cancel=not first)
    if silent is not None:
        setting.save(silent=silent)


def pick_per_day(setting: Setting):
    """10, 20 or 30 new words a day, or a number of the learner's own."""
    n = choose(Settings.per_day_pick, [*((n, Settings.per_day_option.format(n=n)) for n in PER_DAY),
                                       ("own", Settings.per_day_own)])
    if n is None:
        return
    while n == "own":
        answer = ui.line(screens.per_day_ask(MOST_PER_DAY))
        if not answer:
            return  # nothing answer: keep what it was
        n = setting.per_day(answer) or "own"
    setting.save(new_per_day=int(n))


def pick_model(setting: Setting, kind):
    """Switch the conversation or speech model; say what is missing, or where data now goes."""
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


def settings(setting: Setting, speaker):
    """The model rows are there only when models can be switched."""
    while True:
        ui.draw(screens.settings(setting.view()))
        rows = 8 if setting.chosen else 6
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
        elif pick in ("7", "8") and setting.chosen:
            pick_model(setting, "llm" if pick == "7" else "asr")
        else:
            return
        apply_speed(setting, speaker)


def add_phrase(sessions: Sessions):
    ui.draw(screens.add_phrase())
    en = ui.line(Add.en)
    zh = en and ui.line(Add.zh)
    if en and zh:
        gap = ui.line(Add.gap)
        ui.show(Add.added if sessions.add_phrase(en, zh, gap) else Add.exists)


# The main menu, in order: each item is numbered by its place and done by the Sitting method of its name.
MENU = ("study", "test", "translate", "chat", "articles", "settings", "stats")


class Sitting:
    """One run of the program: what the menu items work with, and silent mode for this sitting."""

    def __init__(self, sessions: Sessions, ear, speaker):
        self.sessions, self.ear, self.speaker = sessions, ear, speaker
        self.silent = sessions.silent()

    # Each item returns True when it ended with something to read, so the menu waits for a key.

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
        settings(self.sessions.setting(), self.speaker)
        self.silent = self.sessions.silent()  # a new default applies at once
        return False

    def stats(self):
        stats.show(self.sessions, self.drill)
        return False


def menu(sessions: Sessions, silent):
    ui.draw(screens.main_menu(sessions.today(MENU, silent)))
    return ui.key(Menu.pick)


def loading():
    """A model is still loading when it is first needed (said once)."""
    ui.show(Common.loading)


def run(sessions: Sessions, ear, speaker):
    """Say where data leaves the computer, if it does; on first run choose a deck and whether to speak; then
    the menu until q.

    Silent mode starts from the learner's default and m changes it for this sitting only,
    so a quiet moment in the office does not switch speaking off for good.
    """
    try:
        setting = sessions.setting()
        if leaving := setting.leaving():
            ui.show(*map(screens.leaving, leaving))  # said once, before anything is sent
            ui.key("\n" + ui.keys(enter=Common.go_on))
        if sessions.first_run():
            pick_deck(setting, first=True)
            pick_voice(setting, first=True)
        apply_speed(setting, speaker)
        sitting = Sitting(sessions, ear, speaker)
        items = {str(n): name for n, name in enumerate(MENU, 1)}
        while (pick := menu(sessions, sitting.silent)) != "q":
            if pick == "m":
                sitting.silent = not sitting.silent
                continue
            if pick not in items:
                continue
            try:
                if not getattr(sitting, items[pick])():
                    continue
            except ModelError:  # anything a screen did not handle itself: back to the menu, not out
                speaker.stop()
                ui.bad(Common.no_model)
            ui.key("\n" + ui.keys(enter=Common.to_menu))
    except (KeyboardInterrupt, EOFError):
        ui.show("")
    finally:
        speaker.stop()
    ui.show(Common.goodbye)
