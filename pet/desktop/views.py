from ..core.model import Item
from ..core.rules import DayStep, EntryKind
from ..sessions.exercises.flash import Card
from ..sessions.study import Finished
from ..sessions.views import Ahead, MenuView, StatsView
from ..texts import App, Common, Done, Drill, Exercises, Menu, Settings, Stats


def button(action, label, key=None, value=None, primary=False):
    b = {"action": action, "label": label}
    if key:
        b["key"] = key
    if value is not None:
        b["value"] = value
    if primary:
        b["primary"] = True
    return b


def view(kind, title, progress=None, buttons=(), **fields):
    """What the page draws; its wording is filled in here, never in the page."""
    return {"kind": kind, "title": title, "progress": list(progress) if progress else None,
            "buttons": list(buttons), **fields}


def frame(pages):
    """The window around every view: the pages to go to."""
    return {"title": Menu.title, "nav": [{"page": p, "label": page_name(p)} for p in pages]}


def page_name(page):
    return App.home if page == "home" else getattr(Menu, page)


def to_study(v: MenuView):
    return Menu.joiner.join(text.format(n=n) for n, text in ((v.new, Menu.new), (v.due, Menu.review)) if n)


def to_test(v: MenuView):
    return Menu.joiner.join(text.format(n=n) for n, text in ((v.tests, Menu.tests), (v.to_say, Menu.to_say)) if n)


def next_step(ahead: Ahead):
    note = {DayStep.STUDY: to_study, DayStep.TEST: to_test}.get(ahead.step, lambda _: "")(ahead.day)
    return Menu.next_step.format(step=getattr(Menu, ahead.step)) + (Menu.next_note.format(note=note) if note else "")


def home(v: MenuView, s: StatsView):
    notes = {DayStep.STUDY: to_study(v) or Menu.all_done, DayStep.TEST: to_test(v),
             DayStep.TRANSLATE: Menu.translated.format(n=v.translated) if v.translated else "",
             DayStep.CHAT: Menu.chatted.format(n=v.chatted) if v.chatted else ""}
    steps = [{"step": step, "label": getattr(Menu, step), "note": notes[step], "next": step == v.next,
              "button": button("go", App.start, value=step, primary=step == v.next)} for step in DayStep]
    left = Menu.days_left.format(days=v.days) if v.days else Menu.deck_finished
    memory = {"strong": Stats.strong, "learning": Stats.learning, "fading": Stats.fading, "weak": Stats.weak}
    title = Menu.title if v.day is None else App.date.format(month=v.day.month, day=v.day.day)
    return view("home", title, steps=steps,
                aside=App.streak.format(n=s.streak) if s.streak else "",
                deck={"title": v.deck, "learned": v.learned, "total": v.total,
                      "line": App.deck_left.format(learned=v.learned, total=v.total, left=left)},
                memory={"label": App.memory, "parts": [text.format(n=s.memory[k]) for k, text in memory.items()]},
                article={"label": App.articles, "title": v.article} if v.article else None,
                day_done=Menu.day_done if v.next is None else "",
                voice={"label": App.voice[v.silent],
                       "button": button("voice", App.voice_switch)})


def pick(title, options, current=None, note="", cancel=True):
    """A list to choose one from: options are (value, label, detail) or, in groups, (heading, [(value, ...)])."""
    groups = options if options and isinstance(options[0][1], list) else [("", options)]
    return view("pick", title, note=note, current=current, current_label=App.current,
                groups=[{"heading": heading, "options": [{"value": value, "label": label, "detail": detail}
                                                         for value, label, detail in rows]}
                        for heading, rows in groups],
                buttons=[button("back", Common.cancel, "esc")] if cancel else [])


def message(title, lines, buttons, progress=None):
    return view("message", title, progress, buttons, lines=list(lines))


def gapped(text, gap):
    before, found, after = text.partition(gap) if gap else (text, "", "")
    return {"before": before, "gap": found, "after": after}


def heading(item: Item):
    return {"en": item.en, "ipa": item.ipa if item.kind == EntryKind.WORD else ""}


def card(title, progress, item: Item, back: Card | None):
    """A study card: its front, and once turned its meaning and example."""
    if back is None:
        buttons = [button("known", Exercises.too_easy), button("again", App.play, "tab"),
                   button("turn", Exercises.show_meaning, "enter", primary=True)]
        return view("card", title, progress, buttons, front=heading(item), back=None)
    if item.kind == EntryKind.WORD:
        meanings = [f"{s.pos} {s.zh}".strip() for s in back.senses] or [item.zh]
        example = next(({**gapped(e.en, e.gap), "zh": e.zh} for e in back.sentences[:1]), None)
    else:
        meanings, example = [item.zh], None
    buttons = [button("report", Exercises.report), button("known", Exercises.too_easy),
               button("again", App.play, "tab"), button("rate", Exercises.forgot, "3", "forgot"),
               button("rate", Exercises.unsure, "2", "unsure"), button("rate", Exercises.knew, "1", "knew", True)]
    return view("card", title, progress, buttons, front=heading(item),
                back={"meanings": meanings, "example": example, "note": item.note})


def finished(done: Finished, ahead: Ahead):
    lines = [Done.learned.format(n=done.learned), *([Done.deck_done] if done.deck_done else [])]
    more = [button("more", Done.more.format(n=done.more))] if done.more else []
    if ahead.step:
        buttons = [button("back", Common.to_menu, "esc"), *more, button("next", next_step(ahead), "enter", None, True)]
    else:
        buttons = [button("back", Common.to_menu, "esc"), *[{**b, "key": "enter", "primary": True} for b in more]]
    return message(Done.title, lines, buttons)


def day_after(title, lines, ahead: Ahead):
    """The end of a step of the day: on to the next one, or back to the menu."""
    done = [Menu.day_done] if ahead.day_done else []
    if ahead.step:
        return message(title, [*lines, *done], [button("back", Common.to_menu, "esc"),
                                                 button("next", next_step(ahead), "enter", primary=True)])
    return message(title, [*lines, *done], [button("back", Common.to_menu, "enter", primary=True)])


def nothing_to_test():
    return message(Drill.test, [Drill.nothing_to_test], [button("back", Common.to_menu, "enter", primary=True)])


def voice_choices(first):
    return pick(Settings.voice_ask, [(silent, Settings.voices[silent], "") for silent in (False, True)],
                cancel=not first)
