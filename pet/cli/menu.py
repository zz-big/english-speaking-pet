from functools import partial

from . import articles, screens, stats, ui
from .chat import Chat, confirm
from .drill import Drill
from .. import wording
from ..core.ports import BackupError, DownloadError, ModelError, ModelFiles
from ..core.rules import DayStep, Language, ModelKind
from ..sessions.about_learner import AboutLearner
from ..sessions.backups import Keeping
from ..sessions.factory import Sessions
from ..sessions.settings import LEVELS, MOST_PER_DAY, OWN, PER_DAY, SPEEDS, TIMINGS, VOICES, Setting
from ..texts import Backups, Common, Fetching, Memory, Menu, Settings, Translate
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
        k, at = ui.pick(partial(screens.decks, groups, current, setting.load().pet_name, first), len(ids), at)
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
                                       (OWN, Settings.per_day_own)], now if now in PER_DAY else OWN)
    if n is None:
        return
    while n == OWN:
        answer = ui.line(screens.per_day_ask(MOST_PER_DAY))
        if not answer:
            return
        n = setting.per_day(answer) or OWN
    setting.save(new_per_day=int(n))


def pick_model(setting: Setting, kind):
    options, current = setting.models(kind)
    pick = choose(Settings.llm if kind == ModelKind.LLM else Settings.asr,
                  [(id, wording.model_label(kind, label)) for id, label in options], current)
    if not pick or pick == current:
        return
    switched = setting.switch_model(kind, pick)
    lines = screens.missing_models(switched.missing) if switched.missing else \
        [wording.leaving(switched.leaving)] if switched.leaving else []
    if lines:
        ui.show(*lines)
        ui.press({"enter": Common.go_on}, gap=True)


def settings(sessions: Sessions, speaker):
    setting, hears, at = sessions.setting(), sessions.hears, 0
    while True:
        view, s = setting.view(), setting.load()
        names = [name for _, name, _, _ in screens.settings_rows(view, hears, sessions.about)]
        k, at = ui.pick(partial(screens.settings, view, hears=hears, about=sessions.about), len(names), at)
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
            memory(sessions.about_learner())
        elif pick == "backups":
            if backups(sessions.keeping()) and sessions.first_run():  # its deck is no longer in the library
                pick_deck(setting, first=True)
        elif pick == "about":
            ui.draw(screens.about(sessions.about))
            ui.press({"esc": Common.back}, gap=True)
        else:
            pick_model(setting, pick)
        apply_speed(setting, speaker)


def backups(keeping: Keeping):
    """True once the records are a copy's."""
    at = 0
    while True:
        copies = keeping.all()
        k, at = ui.pick(partial(screens.backups, copies, keeping.folder), len(copies) + 1, at)
        if k == "esc":
            return False
        if k != "enter":
            continue
        try:
            if at == 0:
                keeping.make()
                done = Backups.made
            elif ui.press({"esc": Common.cancel, "restore": Backups.restore},
                          screens.restore_ask(copies[at - 1]) + "  ") == "restore":
                keeping.restore(copies[at - 1].name)
                done = Backups.restored
            else:
                continue
        except BackupError as e:
            ui.bad(Backups.failed.format(error=e))
            done = None
        if done:
            ui.good(done)
        ui.press({"enter": Common.go_on}, gap=True)
        if done and at:
            return True


def memory(learner: AboutLearner):
    at = 0
    while True:
        facts, waiting, mistakes = learner.facts(), learner.waiting(), learner.mistakes()
        at = min(at, max(0, len(facts) - 1))
        k, at = ui.pick(partial(screens.memory_page, facts, waiting, mistakes), len(facts) + bool(waiting), at)
        if k == "enter" and at < len(facts):
            if ui.press({"esc": Common.cancel, "forget": Memory.forget}, screens.forget_ask(facts[at]) + "  ") \
                    == "forget":
                learner.forget(facts[at])
        elif k == "enter" and waiting:
            confirm(learner.confirm, waiting)
        elif k == "esc":
            return


# Each name is also the Sitting method that runs it.
MENU = (*DayStep, "articles", "settings", "stats")
ROWS = (*MENU, "voice", "quit")


class Sitting:
    def __init__(self, sessions: Sessions, ear, speaker):
        self.sessions, self.ear, self.speaker = sessions, ear, speaker
        self.silent = sessions.silent()

    # Each item returns the day's step to run straight after it, or None to go back to the menu.

    def go(self, pick):
        try:
            return getattr(self, pick)()
        except ModelError:
            self.speaker.stop()
            ui.bad(Common.no_model)
            ui.press({"enter": Common.to_menu}, gap=True)
            return None

    def after(self, step):
        return self.sessions.after(step, MENU, self.silent)

    def then(self, step):
        ahead = self.after(step)
        if ahead.day_done:
            ui.show("", Menu.day_done)
        k = ui.press(screens.step_keys(ahead), gap=True)
        return ahead.step if k == "enter" else None

    def drill(self):
        return Drill(self.sessions, self.ear, self.speaker, self.silent)

    def study(self):
        return self.drill().study(lambda: self.after(DayStep.STUDY))

    def test(self):
        return self.then(DayStep.TEST) if self.drill().test() else None

    def translate(self):
        to = choose(Translate.direction, [(d, Translate.directions[d]) for d in Language])
        if not to:
            return None
        translation = Translation(self.sessions, self.ear, self.speaker, self.silent)
        return self.then(DayStep.TRANSLATE) if translation.run(to_english=to == Language.ENGLISH) else None

    def chat(self):
        Chat(self.sessions, self.ear, self.speaker).run()
        return self.then(DayStep.CHAT)

    def articles(self):
        articles.run(self.sessions, self.speaker)

    def settings(self):
        settings(self.sessions, self.speaker)
        self.silent = self.sessions.silent()

    def stats(self):
        stats.show(self.sessions, self.drill)


def menu(sessions: Sessions, silent):
    v = sessions.today(MENU, silent)
    rows = ROWS if sessions.hears else (*MENU, "quit")
    k, at = ui.pick(partial(screens.main_menu, v, voice=sessions.hears), len(rows), MENU.index(v.next) if v.next else 0)
    if k == "esc":
        return "quit" if ui.press({"quit": Menu.quit, "esc": Common.cancel}, Menu.quit_ask + "  ") == "quit" else k
    return rows[at] if k == "enter" else k


def loading(on):
    if on:
        ui.show(Common.loading)


def tuning(done, total, remaining):
    if remaining is not None:
        eta = Common.tuning_eta if done else Common.tuning_limit
        ui.show(Common.tuning.format(done=done + 1, total=total), eta.format(seconds=remaining))


def fetch(files: ModelFiles):
    """Before anything else: every page needs the models. Ctrl+C leaves what has come for the next time."""
    ui.draw(screens.fetch_ask(files.missing()))
    ui.press({"enter": Fetching.start}, gap=True)
    while True:
        shown = None
        try:
            for have, total in files.fetch():
                if shown != (shown := round(have / 1e8)):
                    ui.draw(screens.fetching(have, total))
            return
        except DownloadError as e:
            ui.bad(Fetching.failed)
            ui.note(str(e))
            ui.press({"enter": Fetching.again}, gap=True)


def run(sessions: Sessions, ear, speaker):
    try:
        if files := sessions.fetching():
            fetch(files)
        setting = sessions.setting()
        if leaving := setting.leaving():
            ui.show(*map(wording.leaving, leaving))  # before anything is sent
            ui.press({"enter": Common.go_on}, gap=True)
        if sessions.first_run():
            pick_deck(setting, first=True)
            if sessions.hears:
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
