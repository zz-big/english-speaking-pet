from . import views
from .page import Page
from .. import wording
from ..core.model import About
from ..core.ports import BackupError, ModelError
from ..core.rules import Backend, ModelKind
from ..sessions.about_learner import AboutLearner
from ..sessions.backups import Keeping
from ..sessions.factory import Sessions
from ..sessions.settings import CHOICES, LONGEST_NAME, MOST_MINUTES, MOST_PER_DAY, OWN, Setting
from ..texts import Backups, Errors, Menu, Settings, Uninstall


def choose(page: Page, title, options, current=None):
    page.show(views.choices(title, options, current))
    a = page.wait("pick", "back")
    return a.value if a.name == "pick" else None


def pick_deck(page: Page, setting: Setting, first=False):
    page.show(views.decks(setting.decks(), setting.load().deck, setting.load().pet_name, first))
    while (a := page.wait("pick", "back")).name != "pick":
        if not first:
            return
    setting.pick_deck(a.value)


def pick_voice(page: Page, setting: Setting):
    """Asked once, on the first run."""
    page.show(views.voice_choices())
    while (a := page.wait("pick", "back")).name != "pick":
        pass
    setting.save(silent=bool(a.value))


def own(page: Page, title, prompt, now, read):
    """A number or a name typed by the learner, as `read` takes it; None when they give up."""
    while True:
        page.show(views.ask(title, prompt, str(now)))
        a = page.wait("answer", "back")
        if a.name == "back" or not (a.value or "").strip():
            return None
        now = a.value.strip()
        if value := read(now):
            return value
        page.note(prompt, "bad")


def pick_model(page: Page, setting: Setting, kind):
    options, current = setting.models(kind)
    pick = choose(page, Settings.llm if kind == ModelKind.LLM else Settings.asr,
                  [(id, wording.model_label(kind, label)) for id, label in options], current)
    if not pick or pick == current:
        return
    switched = setting.switch_model(kind, pick)
    if switched.missing:
        page.note(Errors.no_models.format(files="\n".join(switched.missing)), "bad")
    elif switched.leaving:
        page.note(wording.leaving(switched.leaving))


class App:
    """What the settings page can change of the window itself, where there is such a thing."""

    def __init__(self, login=None, dock=None, hide=None, install=None, quit=None, browse=None):
        # Login; a function that shows the app in the Dock or takes it out; one that puts the cat away in the menu bar;
        # what takes the installed app away; one that ends the app;
        # one that opens an address in the browser
        self.login, self.dock, self.hide, self.install, self.quit = login, dock, hide, install, quit
        self.browse = browse


def acceleration(page, control):
    last = None
    while True:
        state = control.view()
        if state != last:
            page.show(views.acceleration(state))
            last = state
        a = page.wait("pick", "back", timeout=0.5 if state.busy else None)
        if not a:
            continue
        if a.name == "back":
            return
        last = mode = None
        if a.value == "mode":
            mode = choose(page, Settings.mode, [(b, views.backend_name(b)) for b in state.options], state.mode)
            if mode is None or mode == state.mode:
                continue
            mode = Backend(mode)
        try:
            page.show(views.message(Settings.acceleration, [Settings.scanning], []))
            for backend in control.apply(mode):
                page.show(views.message(Settings.acceleration, [Settings.measuring.format(backend=backend)], []))
            if mode is None:
                page.note(Settings.scan_ready, "good")
        except ModelError:
            page.note(Settings.scan_failed, "bad")


def settings(page: Page, sessions: Sessions, speaker, app: App, frame, restoring, restored):
    """Most are changed where they stand; the others open a page. `frame` has the window show what was chosen,
    `restoring` is called before the learning records become a copy's, `restored` once they are."""
    setting = sessions.setting()
    while True:
        page.show(views.settings(setting.view(), (app.login.on, app.login.ready) if app.login else None,
                                 setting.load().in_dock if app.dock else None, app.hide is not None,
                                 app.install is not None, sessions.about,
                                 sessions.acceleration.view() if sessions.acceleration else None))
        a = page.wait("pick", "change")
        if a.name == "change":
            change(page, setting, app, *a.value)
            frame()
        elif a.value == "deck":
            pick_deck(page, setting)
        elif a.value == "pet_name":
            if name := own(page, Settings.pet_name, Settings.pet_name_rule.format(most=LONGEST_NAME),
                           setting.load().pet_name, setting.pet_name):
                setting.save(pet_name=name)
                frame()
                page.note(Menu.hello.format(name=name), "good")
        elif a.value == "memory":
            memory(page, sessions.about_learner())
        elif a.value == "backups":
            if backups(page, sessions.keeping(), restoring):
                restored()
        elif a.value == "acceleration" and sessions.acceleration:
            acceleration(page, sessions.acceleration)
        elif a.value == "about":
            about(page, app, sessions.about)
        elif a.value == "uninstall":
            uninstall(page, app, sessions.keeping())
        elif a.value in tuple(ModelKind):
            pick_model(page, setting, a.value)
        speaker.rate = setting.speech_rate()


def change(page: Page, setting: Setting, app: App, name, value):
    now = setting.load()
    if value == OWN:
        value = own(page, Settings.per_day_pick, Settings.per_day_range.format(most=MOST_PER_DAY),
                    now.new_per_day, setting.per_day) if name == "per_day" else \
            own(page, Settings.remind, Settings.remind_range.format(most=MOST_MINUTES), now.remind_every,
                setting.remind_every)
        if value is None:
            return
    if name == "voice":
        setting.save(silent=not value)
    elif name == "per_day":
        setting.save(new_per_day=int(value))
    elif name == "remind":
        setting.save(remind_every=int(value))
    elif value in CHOICES.get(name, ()):
        setting.save(**{name: value})
    elif name == "in_dock" and app.dock:
        setting.save(in_dock=bool(value))
        app.dock(bool(value))
    elif name == "shown" and app.hide:
        app.hide()
    elif name == "login" and app.login and app.login.ready:
        try:
            app.login.set(bool(value))
        except OSError as e:
            page.note(Settings.login_failed.format(error=e), "bad")


def about(page: Page, app: App, it: About):
    page.show(views.about(it))
    while (a := page.wait("update", "github", "back")).name != "back":
        app.browse(it.latest if a.name == "update" else it.repository)


def uninstall(page: Page, app: App, keeping: Keeping):
    """The records go too unless the learner unticks it; then they are copied first, or nothing goes."""
    forget = True
    while True:
        page.show(views.uninstall(keeping.folder, forget))
        a = page.wait("forget", "uninstall", "back")
        if a.name == "back":
            return
        if a.name == "uninstall":
            break
        forget = not forget
    try:
        if not forget:
            keeping.make()
        app.install.remove(forget)
    except (BackupError, OSError) as e:
        page.note(Uninstall.failed.format(error=e), "bad")
        return
    app.quit()


def backups(page: Page, keeping: Keeping, restoring):
    """True once the records are a copy's."""
    while True:
        copies = keeping.all()
        page.show(views.backups(copies, keeping.folder))
        if (a := page.wait("pick", "back")).name == "back":
            return False
        try:
            if a.value == views.MAKE:
                keeping.make()
                page.note(Backups.made, "good")
                continue
            copy = next(b for b in copies if views.copy_value(b) == a.value)
            page.show(views.restore_ask(copy))
            if page.wait("restore", "back").name == "restore":
                page.busy()
                restoring()
                keeping.restore(copy.name)
                page.note(Backups.restored, "good")
                return True
        except BackupError as e:
            page.note(Backups.failed.format(error=e), "bad")


def memory(page: Page, learner: AboutLearner):
    while True:
        facts, waiting = learner.facts(), learner.waiting()
        page.show(views.memory(facts, waiting, learner.mistakes()))
        if (a := page.wait("pick", "back")).name == "back":
            return
        if a.value == views.WAITING:
            confirm(page, learner.confirm, waiting)
            continue
        page.show(views.forget_ask(facts[a.value]))
        if page.wait("forget", "back").name == "forget":
            learner.forget(facts[a.value])


def confirm(page: Page, answer, waiting):
    """Yes or no for each change; Esc leaves the rest for later."""
    for p in waiting:
        page.show(views.confirm_change(p))
        while (a := page.wait("answer", "back")).name != "back" and not isinstance(a.value, bool):
            pass  # a line typed in the chat before
        if a.name == "back":
            return
        answer(p, a.value)

