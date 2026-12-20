from ..core.model import Article, Item, Paragraph
from ..core.profile import Fact, Proposal
from ..core.rules import ArticleView, DayStep, EntryKind, FactStatus, Grade, Judged, Language, Objection, Vote
from ..sessions.articles import chinese, english
from ..sessions.chat import ChatView
from ..sessions.checking import Correction
from ..sessions.exercises.flash import Card
from ..sessions.exercises.say import Spoken
from ..sessions.study import Finished
from ..sessions.translate import Verdict
from ..sessions.settings import VOICES
from ..sessions.views import Ahead, MenuView, SettingsView, SkillView, StatsView
from ..texts import (App, Articles, Chat, Common, Detail, Done, Drill, Errors, Exercises, Memory, Menu, Settings, Stats,
                     Summary, Translate)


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


def memory_parts(s: StatsView):
    return [text.format(n=s.memory[k]) for k, text in
            {"strong": Stats.strong, "learning": Stats.learning, "fading": Stats.fading, "weak": Stats.weak}.items()]


def home(v: MenuView, s: StatsView):
    notes = {DayStep.STUDY: to_study(v) or Menu.all_done, DayStep.TEST: to_test(v),
             DayStep.TRANSLATE: Menu.translated.format(n=v.translated) if v.translated else "",
             DayStep.CHAT: Menu.chatted.format(n=v.chatted) if v.chatted else ""}
    steps = [{"step": step, "label": getattr(Menu, step), "note": notes[step], "next": step == v.next,
              "button": button("go", App.start, value=step, primary=step == v.next)} for step in DayStep]
    left = Menu.days_left.format(days=v.days) if v.days else Menu.deck_finished
    title = Menu.title if v.day is None else App.date.format(month=v.day.month, day=v.day.day)
    return view("home", title, steps=steps,
                aside=App.streak.format(n=s.streak) if s.streak else "",
                deck={"title": v.deck, "learned": v.learned, "total": v.total,
                      "line": App.deck_left.format(learned=v.learned, total=v.total, left=left)},
                memory={"label": App.memory, "parts": memory_parts(s)},
                article={"label": App.articles, "title": v.article} if v.article else None,
                day_done=Menu.day_done if v.next is None else "",
                voice={"label": App.voice[v.silent],
                       "button": button("voice", App.voice_switch)})


def option(value, label, detail="", text="", off=False):
    """A row of a list: `text` stands at its right; an `off` row is shown, not picked."""
    return {"value": value, "label": label, "detail": detail, "text": text, "off": off}


def pick(title, groups, current=None, note="", cancel=True, facts=(), foot="", aside=""):
    """A list to choose one from: groups are (heading, [option, ...]); `facts` are (label, text) pairs above it."""
    return view("pick", title, note=note, current=current, current_label=App.current, aside=aside,
                facts=[{"label": label, "text": text} for label, text in facts], foot=foot,
                groups=[{"heading": heading, "options": list(rows)} for heading, rows in groups],
                buttons=[button("back", Common.back if cancel is True else cancel, "esc")] if cancel else [])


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


def voice_choices(first, current=None):
    return pick(Settings.voice_ask, [("", [option(silent, Settings.voices[silent]) for silent in VOICES])], current,
                cancel=not first and Common.cancel)


def decks(groups, current, first):
    return pick(Menu.welcome if first else Settings.deck,
                [(shelf, [option(d.id, d.title, d.note) for d in group]) for shelf, group in groups], current,
                Menu.first_run if first else "", cancel=not first and Common.cancel)


def choices(title, options, current):
    return pick(title, [("", [option(value, label) for value, label in options])], current, cancel=Common.cancel)


# Settings and what the app remembers

def leaving(w):
    return Errors.leaves_computer.format(what=Errors.sent_voice if w.kind == "asr" else Errors.sent_text, host=w.host)


def model_label(kind, label):
    return label or (Settings.builtin_llm if kind == "llm" else Settings.builtin_asr)


def settings(v: SettingsView):
    rows = [option("deck", Settings.deck, v.deck_note, v.deck),
            option("per_day", Settings.per_day, Settings.per_day_note, Settings.per_day_value.format(n=v.per_day)),
            option("chat_level", Settings.chat_level, text=Settings.chat_levels[v.chat_level]),
            option("speed", Settings.speed, text=Settings.speeds[v.speed]),
            option("correct", Settings.correct, text=Settings.timings[v.timing]),
            option("voice", Settings.voice, text=Settings.voice_states[v.silent]),
            option("memory", Settings.memory, text=Memory.row.format(n=v.remembered))]
    if v.models:
        rows += [option("llm", Settings.llm, text=model_label("llm", v.models[0])),
                 option("asr", Settings.asr, text=model_label("asr", v.models[1]))]
    return pick(Settings.title, [("", rows)])


def fact_line(f: Fact):
    return Memory.fact.format(slot=Memory.slots[f.slot], value=f.value,
                              date=Memory.on.format(date=f.date) if f.date else "")


def memory_ask(p: Proposal):
    if p.observation.status == FactStatus.ENDED:
        return Memory.end_ask.format(old=p.fact.value)
    return Memory.replace_ask.format(slot=Memory.slots[p.fact.slot], new=p.observation.value, old=p.fact.value)


def memory(facts, waiting, mistakes):
    """What the app remembers: picking a fact asks to forget it, picking "waiting" asks about each change."""
    rows = [option(n, fact_line(f), text=Memory.since.format(since=f"{f.since.astimezone():%Y-%m-%d}", times=f.times))
            for n, f in enumerate(facts)]
    groups = [("", rows)] if rows else []
    if waiting:
        groups.append((Memory.waiting, [option("waiting", Memory.confirm, Memory.list_joiner.join(
            memory_ask(p) for p in waiting))]))
    lines = [] if facts or waiting else [Memory.none]
    if mistakes:
        lines.append(Memory.mistakes.format(list=Memory.list_joiner.join(
            Memory.mistake.format(kind=Memory.kinds[k], n=n) for k, n in mistakes)))
    return pick(Memory.title, groups, note="\n".join(lines), foot=Memory.how)


def forget_ask(f: Fact):
    return message(Memory.title, [Memory.forget_ask.format(value=f.value)],
                   [button("back", Common.cancel, "esc"), button("forget", Memory.forget, "enter", primary=True)])


def confirm_change(p: Proposal):
    return message(Memory.title, [memory_ask(p)],
                   [button("back", Memory.skip, "esc"), button("answer", Memory.no, "n", False),
                    button("answer", Memory.yes, "y", True, True)])


# Statistics

def stats(s: StatsView, min_reviews, target, hard_after):
    plan = Stats.plan.format(due=s.due, new=s.new, minutes=max(1, round(s.minutes))) if s.due or s.new \
        else Stats.all_done
    spent = Stats.spent.format(minutes=round(s.spent))
    if s.graded >= min_reviews:
        week = f"{Stats.rate.format(rate=s.recalled / s.graded, target=target)}   {spent}"
    else:
        week = (f"{Stats.counts.format(graded=s.graded, recalled=s.recalled)}   {spent}  "
                f"{Stats.too_few.format(n=min_reviews)}")
    left = Stats.days_left.format(per_day=s.per_day, days=s.days) if s.days else Stats.deck_finished
    deck = Stats.deck_progress.format(deck=s.deck, learned=s.learned, total=s.total)
    facts = [(Stats.today, plan), (Stats.deck, f"{deck}   {left}"), (Stats.memory, "   ".join(memory_parts(s))),
             (Stats.week, week)]
    groups = []
    if s.forgotten:
        groups.append((Stats.forgotten, [
            option(r.entry_id, r.en, r.zh, Stats.misses.format(n=r.misses) +
                   ("   " + Stats.mixed.format(en=r.mixed) if r.mixed else "")) for r in s.forgotten]))
    if s.too_easy:
        groups.append(("", [option("too_easy", Stats.too_easy.format(n=s.too_easy))]))
    return pick(Stats.title, groups, facts=facts, foot=Stats.legend.format(n=hard_after),
                aside=Stats.streak.format(n=s.streak) if s.streak else "")


def too_easy(items):
    return pick(Stats.too_easy_title, [("", [option(i.id, i.en, i.zh, Stats.bring_back) for i in items])],
                note=Stats.too_easy_how)


GRADE_MARKS = {Grade.GOOD: ("\u2713", "good"), Grade.HARD: ("~", ""), Grade.AGAIN: ("\u2717", "bad")}


def detail(item: Item, confusions, skills: list[SkillView]):
    """One word or sentence: what it is mixed up with, and for each skill its curve of forgetting and past grades."""
    lines = [f"{item.use_en}  {item.use_zh}"] if item.use_en != item.en else []
    lines += [Detail.confused.format(en=c.item.en, zh=c.item.zh, n=c.n) for c in confusions[:2]]
    return view("detail", Detail.title, None, [button("back", Common.back, "esc"),
                                                button("practise", Detail.practise, "enter", primary=True)],
                word={"en": item.en, "zh": item.zh}, lines=lines, foot=Detail.legend,
                skills=[{"title": Detail.skill.format(name=Detail.skills[s.skill], lapses=s.lapses, due=s.due),
                         "points": [{"chance": v, "label": Detail.chance.format(days=d, chance=v)}
                                    for d, v in s.points],
                         "grades": [{"day": day, "mark": GRADE_MARKS[g][0], "tone": GRADE_MARKS[g][1]}
                                    for day, g in s.grades]} for s in skills])


# Practice: every exercise is one view made of the parts it needs

def exercise(title, progress, buttons=(), *, prompt, sub="", play=False, **parts):
    """`prompt` is what is asked, `sub` under it; `play` puts a button by it that says the item again. The parts:
    choices, order, gap, mic, field, feedback and answer."""
    return view("exercise", title, progress, buttons, prompt=prompt, sub=sub, play=play,
                **{name: parts.get(name) for name in ("choices", "order", "gap", "mic", "field", "answer")},
                feedback=parts.get("feedback", []))


def mic(label):
    """The microphone button: Enter or a press starts listening; it shows `on` while it listens."""
    return {"label": label, "on": App.listening}


def said(text, tone=""):
    return {"text": text, "tone": tone}


def better(text, changed):
    """A better way to say it, its changed words marked."""
    return {"text": Translate.better.format(text=""), "tone": "",
            "words": [{"text": w, "changed": n in changed} for n, w in enumerate(text.split())]}


def correct_answer(item: Item, confusions):
    lines = []
    if item.kind == EntryKind.WORD and item.use_en != item.en:  # a word practised alone was shown just above
        lines.append(Drill.meaning.format(en=item.en, zh=item.zh))
    if item.note:
        lines.append(item.note)
    lines += [Drill.mix_up.format(en=c.item.en, zh=c.item.zh) for c in confusions[:2]]
    return {"en": item.use_en, "zh": item.use_zh, "lines": lines}


def choice(title, progress, item: Item, shown, picked=None, confusions=()):
    """Meanings to pick from; once picked, which was right and which was picked."""
    def mark(o):
        return "" if picked is None else "good" if o.id == item.id else "bad" if o is picked else ""
    if picked is None:
        return exercise(title, progress, [button("again", App.play, "tab")], prompt=item.en, sub=item.ipa, play=True,
                        choices=[{"label": o.zh, "mark": ""} for o in shown])
    return exercise(title, progress, [button("next", Common.go_on, "enter", primary=True)], prompt=item.en,
                    sub=item.ipa, play=True, choices=[{"label": o.zh, "mark": mark(o)} for o in shown],
                    answer=correct_answer(item, confusions))


def ordering(title, progress, prompt, task, hint=True):
    pool = [{"text": task.parts[i], "used": i < task.done} for i in task.shuffled]
    return exercise(title, progress, [button("hint", Exercises.hint, "enter")] if hint else [], prompt=prompt,
                    order={"pool": pool, "built": " ".join(task.parts[:task.done]), "missed": task.misses > 0,
                           "how": Exercises.order_how})


def filling(title, progress, task, hint=True):
    at = task.spots[task.done] if not task.finished else len(task.gap)
    rest = "".join(c if i in task.given or not c.isalnum() else "_" for i, c in enumerate(task.gap) if i > at)
    how = Exercises.type_it_given if task.given else Exercises.type_it
    return exercise(title, progress, [button("hint", Exercises.hint_one, "enter")] if hint else [],
                    prompt=task.prompt, gap={"before": task.before, "typed": task.gap[:at], "rest": rest,
                                             "after": task.after, "missed": task.misses > 0, "how": how})


def typed_result(title, progress, item: Item, prompt, answer, clean):
    lines = [Drill.meaning.format(en=item.en, zh=item.zh)] if item.kind == EntryKind.WORD and answer != item.en \
        else []
    if not clean:
        lines.append(f"{item.note}  {Drill.try_again}".strip())
    return exercise(title, progress, [button("next", Common.next, "enter", primary=True)], prompt=prompt,
                    feedback=[said(f"{answer} \u2713", "good"), *map(said, lines)])


def say_prompt(title, progress, item: Item):
    return exercise(title, progress, [button("show", Exercises.show_answer, "a")], prompt=item.use_zh,
                    mic=mic(App.talk))


def objections(can_object, heard):
    buttons = [button("next", Common.next, "enter", primary=True)]
    if can_object:
        buttons.insert(0, button("object", Exercises.mine_ok, "w", Objection.FINE))
        if heard:
            buttons.insert(0, button("object", Exercises.misheard, "q", Objection.MISHEARD))
    return buttons


def spoken(title, progress, item: Item, answer, verdict: Spoken, confusions):
    """What was said, and how it was judged: right, also right, or the answer to learn."""
    lines = [said(Common.you_said.format(text=answer))] if answer else []
    if verdict.verdict == Judged.UNJUDGED:
        lines.append(said(Exercises.unjudged, "bad"))
    if verdict.verdict == Judged.ALSO_RIGHT:
        lines.append(said(Exercises.also_right.format(answer=item.use_en), "good"))
        if verdict.better:
            lines.append(better(verdict.better, verdict.changed))
        return exercise(title, progress, [button("again", App.play, "tab"), *objections(False, False)],
                        prompt=item.use_zh, feedback=lines)
    if verdict.unheard:
        lines.append(said(Exercises.not_heard.format(words=Exercises.word_joiner.join(verdict.unheard))))
    return exercise(title, progress, [button("again", App.play, "tab"), *objections(bool(answer), bool(answer))],
                    prompt=item.use_zh, feedback=lines, answer=correct_answer(item, confusions))


def translate_prompt(source, progress, to_english, silent):
    return exercise(Translate.title, progress, [button("show", Exercises.show_answer, "a")],
                    prompt=source, play=not to_english, field=Translate.typing,
                    mic=None if silent else mic(Translate.speak_en if to_english else Translate.speak_zh))


def translated(source, progress, to_english, spoken, v: Verdict, reference, can_object):
    """`spoken` is what was heard, when the answer was said rather than typed."""
    lines = [said(Common.you_said.format(text=spoken))] if spoken else []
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
    return exercise(Translate.title, progress, [button("again", App.play, "tab"),
                                                *objections(can_object, spoken is not None)],
                    prompt=source, play=not to_english, feedback=lines)


def translate_end(done, right, ahead: Ahead | None):
    lines = [Translate.result.format(done=done, right=right) if done else Translate.nothing]
    if ahead is None:
        return message(Translate.title, lines, [button("back", Common.to_menu, "enter", primary=True)])
    return day_after(Translate.title, lines, ahead)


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
    buttons = [button("end", Chat.end, "esc"), button("undo", Chat.undo, "q"), button("again", Chat.again, "tab"),
               button("translate", Chat.translate, "a"), button("hint", Chat.hint, "r")]
    return view("chat", Chat.title, None, buttons, about=chat_about(v), lines=list(lines),
                targets={"heading": Chat.targets, "words": [{"text": en, "used": en in used} for en in v.targets]}
                if v.targets else None, mic=None if silent else mic(Chat.talk), field=Chat.typing.strip(),
                you=Chat.you.format(text="").strip(), pet=Chat.pet)


def hint(zh, en):
    """Only the first English words, so the learner still builds the reply."""
    return [line("", Chat.could_say.format(zh=zh)), line("", Chat.opening.format(words=" ".join(en.split()[:3])))]


def stop_ask():
    return message(Chat.title, [Chat.stop], [button("back", Chat.stop_no, "esc"),
                                             button("stop", Chat.stop_yes, "enter", primary=True)])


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


def learned(facts):
    return Memory.learned.format(list=Memory.joiner.join(fact_line(f) for f in facts))


# Articles

def articles(items: list[Article]):
    rows = [option(a.id, a.title, text=(a.read_at or a.created_at).astimezone().strftime("%m-%d") if a.done
                   else Articles.partly.format(done=a.translated, total=a.paragraphs)) for a in items]
    return pick(Articles.title, [("", [*rows, option("paste", Articles.paste)])],
                note="" if items else Articles.none)


def pasting():
    """A box to paste into; the page sends what it holds as "preview" while it changes, and "answer" to save it."""
    return view("paste", Articles.paste, None, [button("back", Articles.cancel, "esc"),
                                                {**button("answer", Articles.save, primary=True), "field": True}],
                how=Articles.paste_how)


def pasted(parts):
    """What the text pasted will be saved as, or "" when there is nothing in it."""
    if not parts:
        return ""
    title, lang, paragraphs = parts
    size = sum(len(p.split()) if lang == Language.ENGLISH else len(p) for p in paragraphs)
    return Articles.pasted.format(title=title, lang=Articles.langs[lang], n=len(paragraphs),
                                  size=Articles.sizes[lang].format(n=size))


def article(a: Article, paragraphs: list[Paragraph], failed=(), translating=False):
    """The whole article, in the view the learner chose; `place` keeps the page where it was scrolled when only
    the translation changes."""
    def missing(p):
        return {"text": Articles.failed if p.n in failed else Articles.translating if translating
                else Articles.untranslated, "missing": True}

    def part(text, p):
        return {"text": text, "missing": False} if text is not None else missing(p)
    shown = []
    for p in paragraphs:
        en, zh = english(a, p), chinese(a, p)
        parts = {ArticleView.BOTH: [part(en, p), part(zh, p)], ArticleView.ENGLISH: [part(en, p)],
                 ArticleView.CHINESE: [part(zh, p)]}[a.view]
        shown.append({"n": p.n, "parts": parts, "english": en is not None})
    buttons = [button("view", Articles.view, "a")]
    if not translating:
        if any(p.target is None for p in paragraphs):
            buttons.append(button("go_on", Articles.go_on))
        buttons += [button("retranslate", Articles.retranslate), button("rename", Articles.rename),
                    button("delete", Articles.delete)]
    return view("article", a.title, None, [*buttons, button("back", Common.back, "esc")], place=f"article:{a.id}",
                under=Articles.machine.format(direction=Articles.directions[a.lang], view=Articles.views[a.view]),
                paragraphs=shown, lang=a.lang)


def delete_ask(title):
    return message(Articles.title, [Articles.delete_ask.format(title=title)],
                   [button("back", Common.cancel, "esc"), button("delete", Articles.delete, "enter", primary=True)])
