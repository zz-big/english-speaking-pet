from .. import wording
from ..core.model import Article, Item, Paragraph
from ..core.profile import Fact, Proposal
from ..core.rules import (ArticleView, Backend, DayStep, EntryKind, Grade, Judged, Language, ModelKind, Objection,
                          Strength, Vote)
from ..core.text import TITLE_MOST
from ..sessions.articles import chinese, english
from ..sessions.chat import ChatView
from ..sessions.checking import Correction
from ..sessions.exercises.flash import Card
from ..sessions.judging import Verdict
from ..sessions.settings import (COATS, LEVELS, LIVELINESS, OWN, PER_DAY, PET_SIZES, REMINDERS, SPEEDS, THEMES, TIMINGS,
                                 VOICES)
from ..sessions.views import Ahead, MenuView, SettingsView, SkillView, StatsView, Studied, WordView
from ..texts import (About, App, Articles, Backups, Chat, Common, Detail, Drill, Exercises, Fetching, Memory,
                     Menu, Settings, Stats, Summary, Translate, Tray, Uninstall, in_chinese)
from ..wording import fact_line, memory_ask, memory_in_short, model_label, next_step


def button(action, label, key=None, value=None, primary=False, minor=False):
    """A `minor` one goes in the line of small ones under the main buttons."""
    b = {"action": action, "label": label}
    if key:
        b["key"] = key
    if value is not None:
        b["value"] = value
    if primary:
        b["primary"] = True
    if minor:
        b["minor"] = True
    return b


def view(kind, title, progress=None, buttons=(), **fields):
    """What the page draws; its wording is filled in here, never in the page."""
    return {"kind": kind, "title": title, "progress": list(progress) if progress else None,
            "buttons": list(buttons), **fields}


def tuning(done, total, remaining):
    if remaining is None:
        return None
    return {"label": Common.tuning.format(done=done + 1, total=total), "done": done, "total": total,
            "remaining": remaining, "eta": Common.tuning_eta if done else Common.tuning_limit,
            "wait": Common.tuning_wait}


def frame(chosen, back=True, hide=False):
    """Around every view: the bubble's bar, until the first run is over without a way back, and the pet's menu, with
    a way to put it away in the menu bar where there is one, how it looks and behaves, and its questions, every so
    many minutes (0: never)."""
    return {"title": Menu.title, "name": chosen.pet_name, "back": Common.back if back else None, "fold": App.fold,
            "play": App.play,
            "menu": [*(button("go", App.home if p == "home" else getattr(Menu, p), value=p)
                       for p in ("home", "articles", "stats", "settings")),
                     *([button("hide", in_chinese(Tray.hide, chosen.pet_name), "mod+h")] if hide else []),
                     button("quit", Menu.quit, "mod+q")],
            "look": {"coat": chosen.coat, "theme": chosen.theme, "size": chosen.pet_size,
                     "liveliness": chosen.liveliness},
            "remind": {"minutes": chosen.remind_every if back else 0}}


def quiz(name, greeting, asked=None, step=None, picked=None, right=None):
    """A bubble by the folded pet: a greeting in English and Chinese, then a word and its options to pick with 1 2 3,
    once answered which was right; with nothing to ask, a button to the day's next step."""
    en, zh = App.greetings[greeting]
    en, zh = en.format(name=name), in_chinese(zh, name)
    if asked is None:
        return {"en": en, "zh": zh, "buttons": [button("go", App.quiz_go, "enter", step or DayStep.STUDY, True)]}
    item, options = asked
    shown = {"en": en, "zh": zh, "word": item.en, "options": [o.zh for o in options], "buttons": []}
    if picked is None:
        return shown
    note = App.quiz_right if picked == right else App.quiz_wrong.format(zh=options[right].zh)
    return {**shown, "picked": picked, "right": right, "note": note,
            "buttons": [button("quiz", App.quiz_again, "enter", primary=True)]}


def pet(v: MenuView):
    """What the pet shows of the day: the new words left, what it says to remind the learner, whether it is done.
    Reviews are not counted: what was put off would pile up on the cat."""
    say = App.nudge.format(n=v.new) if v.new else App.nudge_step.format(step=getattr(Menu, v.next)) if v.next else ""
    return {"left": v.new, "say": say, "done": v.next is None}


def memory_parts(s: StatsView):
    return [text.format(n=s.memory[k]) for k, text in
            {Strength.STRONG: Stats.strong, Strength.LEARNING: Stats.learning, Strength.FADING: Stats.fading,
             Strength.WEAK: Stats.weak}.items()]


def home(v: MenuView):
    """The day's next step as the one big button; under it the day's four steps with what is left of each, the deck,
    and the way to the other pages."""
    left = Menu.days_left.format(days=v.days) if v.days else Menu.deck_finished
    title = Menu.title if v.day is None else App.date.format(month=v.day.month, day=v.day.day)
    return view("home", title, place="home", aside=Menu.spoken.format(n=v.spoken) if v.spoken else "",
                today={**button("go", App.go_on.format(step=getattr(Menu, v.next)), "enter", v.next, True),
                       "left": App.left[v.next].format(n=v.left(v.next))} if v.next else None,
                done=Menu.day_done,
                steps=[{**button("go", getattr(Menu, s), value=s), "left": v.left(s), "now": s == v.next}
                       for s in DayStep],
                pages=[button("go", getattr(Menu, p), value=p) for p in ("articles", "stats", "settings")],
                deck={"title": v.deck, "learned": v.learned, "total": v.total,
                      "line": App.deck_left.format(learned=v.learned, total=v.total, left=left)},
                voice=switch("voice", Settings.voice, not v.silent))


def option(value, label, detail="", text="", off=False):
    """A row of a list: `text` stands at its right; an `off` row is shown, not picked."""
    return {"value": value, "label": label, "detail": detail, "text": text, "off": off}


def pick(title, groups, current=None, note="", facts=(), foot="", aside="", lead="", place=None):
    """A list to choose one from: groups are (heading, [option, ...]); above it `lead`, the page in a sentence, and
    `facts`, (label, text) pairs; `place` as in `article`. The top bar's arrow, or Esc, goes back."""
    return view("pick", title, place=place, lead=lead, note=note, current=current, current_label=App.current,
                aside=aside, facts=[{"label": label, "text": text} for label, text in facts], foot=foot,
                groups=[{"heading": heading, "options": list(rows)} for heading, rows in groups])


def ask(title, prompt, value=""):
    """A line to type: Enter sends it as "answer", Esc goes back."""
    return view("ask", title, prompt=prompt, value=value,
                buttons=[button("back", Common.cancel, "esc"),
                         {**button("answer", Common.ok, "enter", primary=True), "field": True}])


def message(title, lines, buttons, progress=None):
    return view("message", title, progress, buttons, lines=list(lines))


def gapped(text, gap):
    before, found, after = text.partition(gap) if gap else (text, "", "")
    return {"before": before, "gap": found, "after": after}


def heading(item: Item):
    return {"en": item.en, "ipa": item.ipa if item.kind == EntryKind.WORD else ""}


def card(title, progress, item: Item, back: Card, turned=False):
    """A study card. Its meaning and example go along before it is turned, for the page to keep their room."""
    if item.kind == EntryKind.WORD:
        meanings = [f"{s.pos} {s.zh}".strip() for s in back.senses] or [item.zh]
        example = next(({**gapped(e.en, e.gap), "zh": e.zh} for e in back.sentences[:1]), None)
    else:
        meanings, example = [item.zh], None
    small = [again(), button("known", Exercises.too_easy, minor=True)]
    if turned:
        buttons = [button("rate", Exercises.knew, "1", "knew", True), button("rate", Exercises.unsure, "2", "unsure"),
                   button("rate", Exercises.forgot, "3", "forgot"), *small,
                   button("report", Exercises.report, minor=True)]
    else:
        buttons = [button("turn", Exercises.show_meaning, "enter"), *small]  # or a click on the card
    return view("card", title, progress, buttons, front=heading(item), turned=turned,
                back={"meanings": meanings, "example": example, "note": item.note})


def onward(title, lines, ahead: Ahead, more, seconds):
    """The end of a step of the day: the next step starts by itself after `seconds`, unless the learner goes home or
    asks for `more`; with no next step, the page waits."""
    lines = [*lines, *([Menu.day_done] if ahead.day_done else [])]
    home = button("back", App.to_today, "esc", minor=True)
    if not ahead.step:
        return message(title, lines, [button("more", more, "enter", primary=True), home])
    more = [button("more", more, minor=True)] if more else []
    return view("message", title, None, [button("next", next_step(ahead.step, ahead.day), "enter", primary=True),
                                         *more, home],
                lines=lines, soon={"seconds": seconds, "text": App.soon.format(n=seconds)})


def voice_choices():
    return pick(Settings.voice_ask, [("", [option(silent, Settings.voices[silent]) for silent in VOICES])])


def decks(groups, current, name, first):
    return pick(Menu.welcome if first else Settings.deck,
                [(shelf, [option(d.id, d.title, d.note) for d in group]) for shelf, group in groups], current,
                in_chinese(Menu.first_run, name) if first else "", lead=Menu.hello.format(name=name) if first else "")


def choices(title, options, current):
    return pick(title, [("", [option(value, label) for value, label in options])], current)


# Settings and what the app remembers

def switch(name, label, on, off=""):
    """Changed in place; `off` says why it cannot be."""
    return {"name": name, "label": label, "on": on, "off": off}


def segments(name, label, options, value):
    """A few choices side by side, changed in place."""
    return {"name": name, "label": label, "options": [{"value": v, "label": text} for v, text in options],
            "value": value}


def link(name, label, text="", detail=""):
    """Opens a page of its own."""
    return {"name": name, "label": label, "text": text, "detail": detail}


def with_own(options, value):
    """The choices, and a number of the learner's own, shown when it is the one in use."""
    own = value not in [v for v, _ in options]
    return [*options, (OWN, Settings.own_value.format(n=value) if own else Settings.own)], OWN if own else value


def backend_name(mode):
    return Settings.automatic if mode == Backend.AUTO else mode


def acceleration(v):
    def status(kind):
        if kind in v.remote:
            return Settings.remote_model
        if kind in v.overrides:
            return Settings.fixed_device.format(device=v.overrides[kind])
        return v.running.get(kind, Settings.inactive)

    facts = []
    if v.device:
        name = Settings.device_memory.format(name=v.device, size=v.memory) if v.memory else v.device
        facts.append((Settings.current_device, name))
    facts += [(Settings.llm, status(ModelKind.LLM)), (Settings.asr, status(ModelKind.ASR))]
    if v.checked:
        facts.append((Settings.last_scan, v.checked))
    if v.allocations:
        if plan := v.allocations.get(frozenset({ModelKind.LLM})):
            facts.append((Settings.text_plan, plan[ModelKind.LLM]))
        if plan := v.allocations.get(frozenset({ModelKind.ASR})):
            facts.append((Settings.speech_plan, plan[ModelKind.ASR]))
        if plan := v.allocations.get(frozenset(ModelKind)):
            facts.append((Settings.voice_plan, Settings.voice_allocation.format(llm=plan[ModelKind.LLM],
                                                                                asr=plan[ModelKind.ASR])))
    elif v.recommended:
        facts.append((Settings.recommended, v.recommended))
    locked = len(v.remote) + len(v.overrides) == len(ModelKind)
    rows = [option("mode", Settings.mode, text=backend_name(v.mode), off=locked or v.busy)]
    note = Settings.no_local if locked else Settings.scan_busy if v.busy else ""
    if v.mode != Backend.AUTO and any(b != v.mode for b in v.running.values()):
        note = Settings.fallback
    panel = pick(Settings.acceleration, [("", rows)], facts=facts, note=note,
                 foot="" if locked else Settings.scan_detail)
    label = Settings.scan_wait if v.busy and not locked else Settings.scan
    scan = button("pick", label, value="scan", primary=True)
    if locked or v.busy:
        scan["disabled"] = True
    panel["buttons"].append(scan)
    return panel


def settings(v: SettingsView, login=None, dock=None, can_hide=False, installed=False, about=None, speed=None):
    """`login` is (on, ready) and `dock` whether the app is in the Dock, where there are such things."""
    chosen = v.chosen
    per_day, days = with_own([(int(n), n) for n in PER_DAY], chosen.new_per_day)
    remind, every = with_own([(m, Settings.reminds[m]) for m in REMINDERS], chosen.remind_every)
    pet_rows = [link("pet_name", Settings.pet_name, chosen.pet_name),
                segments("remind", Settings.remind, remind, every),
                segments("liveliness", Settings.liveliness, [(x, Settings.lively[x]) for x in LIVELINESS],
                         chosen.liveliness)]
    if can_hide:  # the page is only seen while the cat is
        pet_rows.append(switch("shown", Settings.shown, True))
    if login:
        pet_rows.append(switch("login", Settings.login, login[0], "" if login[1] else Settings.login_not_ready))
    if dock is not None:
        pet_rows.append(switch("in_dock", Settings.dock, dock))
    data = [link("backups", Backups.title)]
    if v.models:
        data += [link(ModelKind.LLM, Settings.llm, model_label(ModelKind.LLM, v.models[ModelKind.LLM])),
                 link(ModelKind.ASR, Settings.asr, model_label(ModelKind.ASR, v.models[ModelKind.ASR]))]
    if speed:
        label = backend_name(speed.mode)
        if speed.mode == Backend.AUTO and speed.running:
            label = Settings.auto_running.format(backend=next(iter(speed.running.values())))
        data.append(link("acceleration", Settings.acceleration, label))
    if about:
        data.append(link("about", About.title, about.version))
    if installed:
        data.append(link("uninstall", Uninstall.title))
    rows = {"study": [link("deck", Settings.deck, v.deck, v.deck_note),
                      segments("per_day", Settings.per_day, per_day, days)],
            "sound": [switch("voice", Settings.voice, not chosen.silent),
                      segments("speed", Settings.speed, [(s, Settings.speeds[s]) for s in SPEEDS], chosen.speed)],
            "chat": [segments("chat_level", Settings.level_row, [(c, Settings.chat_levels[c]) for c in LEVELS],
                              chosen.chat_level),
                     segments("correct", Settings.correct_row, [(t, Settings.timings[t]) for t in TIMINGS],
                              chosen.correct),
                     link("memory", Settings.memory, Memory.row.format(n=v.remembered))],
            "look": [segments("coat", Settings.coat, [(c, Settings.coats[c]) for c in COATS], chosen.coat),
                     segments("theme", Settings.theme, [(t, Settings.themes[t]) for t in THEMES], chosen.theme),
                     segments("pet_size", Settings.pet_size, [(s, Settings.pet_sizes[s]) for s in PET_SIZES],
                              chosen.pet_size)],
            "pet": pet_rows, "data": data}
    return view("settings", Settings.title, place="settings",
                groups=[{"heading": Settings.groups[g], "rows": r} for g, r in rows.items()])


MAKE = "make"  # picked on the backups' page, beside the copies themselves
WAITING = "waiting"  # picked on the page of what the app remembers, beside the facts


def copy_value(copy):
    """What picking a copy sends: marked, so that no file name can be taken for MAKE."""
    return f"at:{copy.name}"


def backups(copies, folder):
    groups = [("", [option(MAKE, Backups.make)])]
    if copies:
        groups.append((Backups.earlier, [option(copy_value(b), Backups.row.format(at=b.at),
                                                text=Backups.learned.format(n=b.learned)) for b in copies]))
    return pick(Backups.title, groups, note=Backups.how.format(folder=folder))


def restore_ask(copy):
    return message(Backups.title, [Backups.ask.format(at=copy.at)],
                   [button("back", Common.cancel, "esc"), button("restore", Backups.restore, "enter", primary=True)])


def about(it):
    return message(About.title, [About.version.format(version=it.version)],
                   [button("update", About.update, "enter", primary=True),
                    button("github", About.github)] if it.repository else [])


def uninstall(folder, forget):
    v = message(Uninstall.title, [Uninstall.ask],
                [button("back", Common.cancel, "esc", primary=True), button("uninstall", Uninstall.title)])
    return {**v, "check": {"action": "forget", "label": Uninstall.forget, "on": forget},
            "after": Uninstall.forgotten if forget else Uninstall.kept.format(folder=folder)}


def gigabytes(n):
    return f"{n / 1e9:.1f}"


def fetch_ask(left):
    return message(Fetching.title, [Fetching.ask.format(size=gigabytes(left))],
                   [button("fetch", Fetching.start, "enter", primary=True)])


def fetching(have, total):
    lines = [Fetching.going.format(have=gigabytes(have), total=gigabytes(total))]
    return view("message", Fetching.title, lines=lines, share=round(have / total, 3))


def fetch_failed(error):
    return message(Fetching.title, [Fetching.failed, str(error)],
                   [button("fetch", Fetching.again, "enter", primary=True)])


def memory(facts, waiting, mistakes):
    """What the app remembers: picking a fact asks to forget it, picking WAITING asks about each change."""
    rows = [option(n, fact_line(f), text=Memory.since.format(since=f"{f.since.astimezone():%Y-%m-%d}", times=f.times))
            for n, f in enumerate(facts)]
    groups = [("", rows)] if rows else []
    if waiting:
        groups.append((Memory.waiting, [option(WAITING, Memory.confirm, Memory.list_joiner.join(
            memory_ask(p) for p in waiting))]))
    lines = [] if facts or waiting else [Memory.none]
    if mistakes:
        lines.append(Memory.mistakes.format(list=Memory.list_joiner.join(
            Memory.mistake.format(kind=Memory.kinds[k], n=n) for k, n in mistakes)))
    return pick(Memory.title, groups, note="\n".join(lines), foot=Memory.how)


def forget_ask(f: Fact):
    return message(Memory.title, [Memory.forget_ask.format(value=f.value)],
                   [button("back", Common.cancel, "esc", primary=True), button("forget", Memory.forget)])


def confirm_change(p: Proposal):
    return message(Memory.title, [memory_ask(p)],
                   [button("back", Memory.skip, "esc"), button("answer", Memory.no, "n", False),
                    button("answer", Memory.yes, "y", True, True)])


# Statistics

def stats(s: StatsView, min_reviews, target, hard_after):
    spent = Stats.spent.format(minutes=round(s.spent))
    if s.graded >= min_reviews:
        week = f"{Stats.rate.format(rate=s.recalled / s.graded, target=target)}   {spent}"
    else:
        week = (f"{Stats.counts.format(graded=s.graded, recalled=s.recalled)}   {spent}  "
                f"{Stats.too_few.format(n=min_reviews)}")
    deck = Stats.deck_progress.format(deck=s.deck, learned=s.learned, total=s.total)
    facts = [(Stats.today, wording.day_plan(s)), (Stats.deck, f"{deck}   {wording.deck_left(s)}"),
             (Stats.memory, "   ".join(memory_parts(s))), (Stats.week, week)]
    groups = []
    if s.forgotten:
        groups.append((Stats.forgotten, [
            option(r.entry_id, r.en, r.zh, Stats.misses.format(n=r.misses) +
                   ("   " + Stats.mixed.format(en=r.mixed) if r.mixed else "")) for r in s.forgotten]))
    if s.too_easy:
        groups.append(("", [option("too_easy", Stats.too_easy.format(n=s.too_easy))]))
    return pick(Stats.title, groups, lead=memory_in_short(s), facts=facts, foot=Stats.legend.format(n=hard_after),
                aside=Stats.streak.format(n=s.streak) if s.streak else "", place="stats")


def too_easy(items):
    return pick(Stats.too_easy_title, [("", [option(i.id, i.en, i.zh, Stats.bring_back) for i in items])],
                note=Stats.too_easy_how)


GRADE_MARKS = {Grade.GOOD: ("\u2713", "good"), Grade.HARD: ("~", ""), Grade.AGAIN: ("\u2717", "bad")}


def detail(item: Item, confusions, skills: list[SkillView]):
    """One word or sentence: what it is mixed up with, and for each skill its curve of forgetting and past grades."""
    lines = [f"{item.use_en}  {item.use_zh}"] if item.use_en != item.en else []
    lines += [Detail.confused.format(en=c.item.en, zh=c.item.zh, n=c.n) for c in confusions[:2]]
    return view("detail", Detail.title, None, [button("practise", Detail.practise, "enter", primary=True)],
                word={"en": item.en, "zh": item.zh}, lines=lines, foot=Detail.legend,
                skills=[{"title": Detail.skill.format(name=Detail.skills[s.skill], lapses=s.lapses, due=s.due),
                         "points": [{"chance": v, "label": Detail.chance.format(days=d, chance=v)}
                                    for d, v in s.points],
                         "grades": [{"day": day, "mark": GRADE_MARKS[g][0], "tone": GRADE_MARKS[g][1]}
                                    for day, g in s.grades]} for s in skills])


# Practice: every exercise is one view made of the parts it needs

def exercise(title, progress, buttons=(), *, prompt, sub="", play=False, **parts):
    """`prompt` is what is asked, `sub` under it; `play` puts a button by it that says the item again. The parts:
    choices, order, gap, mic, field, feedback and answer. `tall`: its answer takes more room, kept from the start."""
    return view("exercise", title, progress, buttons, prompt=prompt, sub=sub, play=play,
                **{name: parts.get(name) for name in ("choices", "order", "gap", "mic", "field", "answer")},
                feedback=parts.get("feedback", []), tall=parts.get("tall", False),
                **({"keepModels": True} if parts.get("keep_models") else {}))


def mic(label):
    """The microphone button: Enter or a press starts listening; it shows `on` while it listens."""
    return {"label": label, "on": App.listening, "start": App.preparing,
            "recognizing": App.recognizing,
            "typing": App.to_typing, "voice": App.to_voice}


def said(text, tone=""):
    return {"text": text, "tone": tone}


def better(text, changed):
    """A better way to say it, its changed words marked."""
    return {"text": Translate.better.format(text=""), "tone": "",
            "words": [{"text": w, "changed": n in changed} for n, w in enumerate(text.split())]}


def correct_answer(item: Item, confusions, chosen=False):
    """What the page does not show already: `chosen` from meanings, the word's own is among them; said from Chinese, the
    sentence's is the question."""
    lines = []
    if not chosen and item.kind == EntryKind.WORD and item.use_en != item.en:
        lines.append(Drill.meaning.format(en=item.en, zh=item.zh))
    if item.note:
        lines.append(item.note)
    lines += [Drill.mix_up.format(en=c.item.en, zh=c.item.zh) for c in confusions[:2]]
    return {"en": item.use_en, "zh": item.use_zh if chosen else "", "lines": lines}


def again():
    return button("again", App.play, "tab", minor=True)


def choice(title, progress, item: Item, shown, picked=None, confusions=()):
    """Meanings to pick from; once picked, which was right and which was picked."""
    def mark(o):
        return "" if picked is None else "good" if o.id == item.id else "bad" if o is picked else ""
    if picked is None:
        return exercise(title, progress, [again()], prompt=item.en, sub=item.ipa,
                        play=True,
                        choices=[{"label": o.zh, "mark": ""} for o in shown], tall=True)
    return exercise(title, progress, [button("next", Common.go_on, "enter", primary=True), again()], prompt=item.en,
                    sub=item.ipa, play=True, choices=[{"label": o.zh, "mark": mark(o)} for o in shown],
                    answer=correct_answer(item, confusions, chosen=True), tall=True)


def ordering(title, progress, prompt, task, hint=True):
    pool = [{"text": task.parts[i], "used": i < task.done} for i in task.shuffled]
    return exercise(title, progress, [*([button("hint", Exercises.hint, "enter")] if hint else []), again()],
                    prompt=prompt, tall=True,
                    order={"pool": pool, "built": " ".join(task.parts[:task.done]), "missed": task.misses > 0,
                           "how": Exercises.order_how})


def filling(title, progress, task, hint=True):
    at = task.spots[task.done] if not task.finished else len(task.gap)
    rest = "".join(c if i in task.given or not c.isalnum() else "_" for i, c in enumerate(task.gap) if i > at)
    how = Exercises.type_it
    return exercise(title, progress, [*([button("hint", Exercises.hint_one, "enter")] if hint else []), again()],
                    prompt=task.prompt, gap={"before": task.before, "typed": task.gap[:at], "rest": rest,
                                             "after": task.after, "missed": task.misses > 0, "how": how})


def typed_result(asked, item: Item, answer, clean):
    """`asked`, the ordering or filling as it was finished, stays where it is with a tick; what there is to add goes
    where the instructions were."""
    lines = [Drill.meaning.format(en=item.en, zh=item.zh)] if item.kind == EntryKind.WORD and answer != item.en \
        else []
    if not clean:
        lines.append(f"{item.note}  {Drill.try_again}".strip())
    part = "order" if asked["order"] else "gap"
    return {**asked, part: {**asked[part], "how": "", "done": True}, "feedback": [said(line) for line in lines],
            "buttons": [button("next", Common.next, "enter", primary=True), again()]}


def say_prompt(title, progress, item: Item):
    return exercise(title, progress, [button("show", Exercises.show_answer, "a")], prompt=item.use_zh,
                    mic=mic(App.talk), tall=True)


def objections(can_object, heard):
    buttons = [button("next", Common.next, "enter", primary=True)]
    if can_object:
        buttons.insert(0, button("object", Exercises.mine_ok, "w", Objection.FINE))
        if heard:
            buttons.insert(0, button("object", Exercises.misheard, "q", Objection.MISHEARD))
    return buttons


def spoken(title, progress, item: Item, answer, v: Verdict, confusions):
    """What was said, and how it was judged: right, also right, or the answer to learn."""
    lines = [said(Common.you_said.format(text=answer))] if answer else []
    if v.verdict == Judged.UNJUDGED:
        lines.append(said(Exercises.unjudged, "bad"))
    if v.verdict == Judged.ALSO_RIGHT:
        lines.append(said(Exercises.also_right.format(answer=item.use_en), "good"))
        if v.better:
            lines.append(better(v.better, v.changed))
        return exercise(title, progress, [*objections(False, False), again()],
                        prompt=item.use_zh, feedback=lines, tall=True)
    if v.unheard:
        lines.append(said(Exercises.not_heard.format(words=Exercises.word_joiner.join(v.unheard))))
    return exercise(title, progress, [*objections(bool(answer), bool(answer)),
                                      again()],
                    prompt=item.use_zh, feedback=lines, answer=correct_answer(item, confusions), tall=True)


def translate_prompt(source, progress, to_english, silent):
    other = Language.CHINESE if to_english else Language.ENGLISH
    switch = Translate.switch.format(direction=Translate.directions[other])
    return exercise(Translate.title, progress, [button("show", Exercises.show_answer, "a"),
                                                *([] if to_english else [again()]),
                                                button("switch", switch, minor=True)],
                    prompt=source, play=not to_english,
                    field=App.type_here,
                    mic=None if silent else mic(Translate.speak_en if to_english else Translate.speak_zh))


def answered(answer, spoken):
    return said(Common.you_said.format(text=answer) if spoken else Translate.typing + answer)


def translating(answer, spoken, *, correct=False):
    return {"kind": "translation", "answer": answered(answer, spoken), "correct": correct,
            "status": Translate.right if correct else Translate.judging}


def translated(source, progress, to_english, answer, spoken, v: Verdict, reference, can_object):
    lines = [answered(answer, spoken)] if answer else []
    if v.verdict == Judged.UNJUDGED:
        lines.append(said(Translate.unjudged, "bad"))
    if v.verdict == Judged.RIGHT:
        lines.append(said(Translate.meaning_right if v.better else Translate.right, "good"))
        if v.better:
            lines.append(better(v.better, v.changed))
    else:
        if v.verdict == Judged.WRONG:
            lines.append(said(Translate.wrong, "bad"))
        lines.append(said(Translate.reference.format(text=reference)))
    return exercise(Translate.title, progress, [*objections(can_object, spoken),
                                                again()],
                    prompt=source, play=not to_english, feedback=lines, keep_models=True)


# Chat

def line(who, text, zh=""):
    """A line of the talk: "you", "pet", or a note ("", "good", "bad")."""
    return {"who": who, "text": text, "zh": zh}


def chat_about(v: ChatView):
    lines = [Chat.topic.format(slot=Memory.slots[v.topic.slot], value=v.topic.value,
                               date=Memory.on.format(date=v.topic.date) if v.topic.date else "")] if v.topic else []
    if v.practise:
        lines.append(Chat.practise.format(kind=Memory.kinds[v.practise]))
    return lines


def chat(v: ChatView, lines, used, silent):
    """The talk so far; the friend's next line streams in as "reply" and "sentence" events."""
    buttons = [button(action, label, key, minor=True) for action, label, key in (
        ("hint", Chat.hint, "r"), ("translate", Chat.translate, "a"), ("again", Chat.again, "tab"),
        ("undo", Chat.undo, "q"), ("end", Chat.end, "x"))]
    return view("chat", v.name, None, buttons, thinking=App.thinking, about=chat_about(v), lines=list(lines),
                targets={"heading": Chat.targets, "words": [{"text": en, "used": en in used} for en in v.targets]}
                if v.targets else None, mic=None if silent else mic(Chat.talk),
                field=App.type_here)


def hint(zh, en):
    return [line("", text) for text in wording.hint(zh, en)]


def correction(c: Correction, n, total):
    """One of the mistakes found, to vote on: worth reviewing, fine as it was, or misheard."""
    lines = [Summary.heard.format(text=c.heard), Summary.better.format(text=c.better)]
    if c.reason is None:
        return message(Summary.title, [*lines, Summary.no_reason], [button("next", Common.next, "enter", primary=True)],
                       (n, total))
    return message(Summary.title, [*lines, Summary.reason.format(text=c.reason), Summary.zh.format(text=c.zh)],
                   [button("vote", Summary.misheard, "q", Vote.MISHEARD),
                    button("vote", Summary.fine, "w", Vote.UNNEEDED),
                    button("vote", Summary.add, "enter", Vote.USEFUL, True)], (n, total))


# Articles

def articles(items: list[Article]):
    rows = [option(a.id, a.title, text=(a.read_at or a.created_at).astimezone().strftime("%m-%d") if a.done
                   else Articles.partly.format(done=a.translated, total=a.paragraphs)) for a in items]
    return pick(Articles.title, [("", [*rows, option("paste", Articles.paste)])],
                note="" if items else Articles.none, place="articles")


def pasting():
    save = button("paste", Articles.save, "mod+enter", primary=True)  # Enter is a new line
    return view("paste", Articles.paste, None, [button("back", Articles.cancel, "esc"), save],
                how=Articles.paste_how, titleOnly=Articles.title_only.format(n=TITLE_MOST))


def pasted(parts):
    """What the text pasted will be saved as, or "" when there is nothing in it."""
    return wording.pasted(parts) if parts else ""


def word(found: WordView | None, text):
    """A word of the article looked up; `button` adds it to what is studied, `note` says why there is none."""
    close = button("word", Articles.close)
    if found is None:
        return {"en": text, "ipa": "", "lines": [], "note": Articles.not_found.format(word=text), "button": None,
                "close": close}
    add = found.studied == Studied.ADDABLE
    return {"en": found.item.en, "ipa": found.item.ipa,
            "lines": [f"{s.pos} {s.zh}".strip() for s in found.senses] or [found.item.zh],
            "note": Articles.studied[found.studied],
            "button": button("want", Articles.add_word, value=found.item.id) if add else None, "close": close}


def article(a: Article, paragraphs: list[Paragraph], failed=(), translating=False, looked_up=None):
    """The whole article, in the view the learner chose, and the word last looked up in it; `place` names
    a page that is drawn again, or gone back to, where it was."""
    def missing(p):
        return {"text": Articles.failed if p.n in failed else Articles.translating if translating
                else Articles.untranslated, "missing": True}

    def part(text, p, words=False):  # `words`: each can be looked up by a click
        return {"text": text, "missing": False, "words": words} if text is not None else missing(p)
    shown = []
    for p in paragraphs:
        en, zh = english(a, p), chinese(a, p)
        parts = {ArticleView.BOTH: [part(en, p, True), part(zh, p)],
                 ArticleView.ENGLISH: [part(en, p, True)],
                 ArticleView.CHINESE: [part(zh, p)]}[a.view]
        shown.append({"n": p.n, "parts": parts, "english": en is not None})
    # The first two are the page's own: it knows what is on screen.
    buttons = [button("page_down", Articles.next_page, "down"),
               *([button("read_top", App.read, "tab")] if any(p["english"] for p in shown) else []),
               button("view", Articles.view, "a"), button("look_up", Articles.look_up, minor=True)]
    if not translating:
        if any(p.target is None for p in paragraphs):
            buttons.append(button("go_on", Articles.go_on, minor=True))
        buttons += [button("retranslate", Articles.retranslate, minor=True),
                    button("rename", Articles.rename, minor=True), button("delete", Articles.delete, minor=True)]
    return view("article", a.title, None, buttons, place=f"article:{a.id}",
                under=Articles.machine.format(direction=Articles.directions[a.lang], view=Articles.views[a.view]),
                paragraphs=shown, lang=a.lang, word=looked_up)


def delete_ask(title):
    return message(Articles.title, [Articles.delete_ask.format(title=title)],
                   [button("back", Common.cancel, "esc", primary=True), button("delete", Articles.delete)])
