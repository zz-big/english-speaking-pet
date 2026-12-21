import re

from ..texts import (About, Articles, Backups, Chat, Common, Detail, Done, Drill, Errors, Exercises, Fetching, Input,
                     Memory, Menu, Review, Settings, Stats, Summary, Tech, Translate, in_chinese)
from .ui import blue, bold, dim, focus, green, keys, red, typed
from .view import Screen, column, width
from ..core.model import Article, Paragraph
from ..core.rules import ArticleView, DayStep, EntryKind, Grade, Language, ModelKind, Step, Vote
from ..sessions.articles import chinese, english
from ..sessions.views import Ahead, MenuView, SettingsView, SkillView, StatsView, WordView

LABELS = 12
STATS_LABELS = 8
STREAK_GAP = " " * 10


# Space is Enter everywhere, so hints name only Enter; answer.key adds Tab and Esc. Shared dicts: treat as read only.
KEYS = {
    "front": {"enter": Exercises.show_meaning, "known": Exercises.too_easy},
    "back": {"1": Exercises.knew, "2": Exercises.unsure, "3": Exercises.forgot, "known": Exercises.too_easy,
             "report": Exercises.report},
    "next": {"enter": Common.next},
    "said": {"enter": Common.next, "w": Exercises.mine_ok, "q": Exercises.misheard},
    "continue": {"enter": Common.go_on},
    "order": {Exercises.first_letter: Exercises.order_how, "enter": Exercises.hint},
    "say": {"enter": Exercises.speak, "a": Exercises.show_answer},
    "vote": {"enter": Summary.add, "w": Summary.fine, "q": Summary.misheard},
    "vote_typed": {"enter": Summary.add, "w": Summary.fine},
    "chat": {"enter": Chat.talk, "a": Chat.translate, "r": Chat.hint, "e": Chat.type, "tab": Chat.again,
             "q": Chat.undo, "esc": Chat.end},
    "chat_typed": {"enter": Chat.type, "a": Chat.translate, "r": Chat.hint, "esc": Chat.end},
    "stop": {"enter": Chat.stop_yes, "esc": Chat.stop_no},
}


def pointer(on):
    return focus("›") if on else " "


def list_keys(enter, back=True):
    return {"↑↓": Common.move, "enter": enter} | ({"esc": Common.back} if back else {})


def fill_keys():
    return {Exercises.letters: Exercises.type_it, "enter": Exercises.hint_one}


def finish_keys(more, ahead: Ahead):
    if ahead.step:
        return {"enter": next_step(ahead), **({"more": Done.more.format(n=more)} if more else {}), "esc": Common.back}
    labels = {"enter": Done.more.format(n=more) if more else Common.to_menu}
    if more:
        labels["esc"] = Common.back
    return labels


def to_study(v: MenuView):
    return Menu.joiner.join(text.format(n=n) for n, text in ((v.new, Menu.new), (v.due, Menu.review)) if n)


def to_test(v: MenuView):
    return Menu.joiner.join(text.format(n=n) for n, text in ((v.tests, Menu.tests), (v.to_say, Menu.to_say)) if n)


def next_step(ahead: Ahead):
    note = {DayStep.STUDY: to_study, DayStep.TEST: to_test}.get(ahead.step, lambda _: "")(ahead.day)
    return Menu.next_step.format(step=getattr(Menu, ahead.step)) + (Menu.next_note.format(note=note) if note else "")


def step_keys(ahead: Ahead):
    return {"enter": next_step(ahead), "esc": Common.to_menu} if ahead.step else {"enter": Common.to_menu}


def main_menu(v: MenuView, at, voice=True):
    study, tests = to_study(v), to_test(v)
    notes = {"study": dim(study or Menu.all_done), "test": dim(tests),
             "translate": dim(Menu.translated.format(n=v.translated)) if v.translated else "",
             "chat": dim(Menu.chatted.format(n=v.chatted)) if v.chatted else "",
             "articles": dim(clip(v.article, TITLE_WIDTH)) if v.article else ""}
    lines, last = [], len(v.items)
    for n, name in enumerate(v.items, 1):
        lines.append(column(f"{pointer(n - 1 == at)} {n}  {getattr(Menu, name)}", notes.get(name, ""), LABELS + 5))
        if name == "study":
            left = Menu.days_left.format(days=v.days) if v.days else Menu.deck_finished
            lines.append("     " + dim(Menu.deck_line.format(deck=v.deck, learned=v.learned, total=v.total, left=left)))
    lines.append("")
    if voice:
        state = Menu.off if v.silent else Menu.on
        spoken = f"   {Menu.spoken.format(n=v.spoken)}" if v.spoken else ""
        lines.append(column(f"{pointer(at == last)} {last + 1}  {Menu.voice}", dim(state + spoken), LABELS + 5))
    quit_at = last + voice
    lines.append(f"{pointer(at == quit_at)} {quit_at + 1}  {Menu.quit}")
    enter = Menu.start if at < last else Menu.quit if at == quit_at else Menu.switch
    return Screen(Menu.title, (*lines, *(() if v.next else ("", dim(Menu.day_done)))), list_keys(enter, back=False))


def decks(groups, current, name, first, at):
    rows, n = [], 0
    for shelf, group in groups:
        if len(groups) > 1:
            rows.append(dim(shelf))
        for d in group:
            n += 1
            mark = "  " + Settings.deck_current if d.id == current else ""
            rows.append(column(f"{pointer(n - 1 == at)} {n:>2}  {d.title}", f"{dim(d.note)}{mark}", 20))
        rows.append("")
    head = (Menu.hello.format(name=name), in_chinese(Menu.first_run, name), "") if first else ()
    return Screen(Menu.welcome if first else Settings.deck, (*head, *rows[:-1]), list_keys(Common.ok, not first))


def options(title, labels, current, back, at):
    at_mark = max(map(width, labels)) + 9
    rows = (column(f"{pointer(n == at)} {n + 1}  {label}", Settings.deck_current if n == current else "", at_mark)
            for n, label in enumerate(labels))
    return Screen(title, tuple(rows), list_keys(Common.ok, back))


def settings_rows(v: SettingsView, hears=True, about=None):
    """(group, name, label, value) in the order shown; the name says what Enter on the row changes."""
    rows = [("study", "deck", Settings.deck, f"{v.deck}  {dim(v.deck_note)}"),
            ("study", "per_day", Settings.per_day,
             Settings.per_day_value.format(n=v.chosen.new_per_day)),
            ("sound", "voice", Settings.voice, Settings.voice_states[v.chosen.silent]),
            ("sound", "speed", Settings.speed, Settings.speeds[v.chosen.speed]),
            ("chat", "chat_level", Settings.level_row, Settings.chat_levels[v.chosen.chat_level]),
            ("chat", "correct", Settings.correct_row, Settings.timings[v.chosen.correct]),
            ("chat", "memory", Settings.memory, Memory.row.format(n=v.remembered)),
            ("data", "backups", Backups.title, "")]
    if v.models:
        rows += [("data", ModelKind.LLM, Settings.llm, model_label(ModelKind.LLM, v.models[0])),
                 ("data", ModelKind.ASR, Settings.asr, model_label(ModelKind.ASR, v.models[1]))]
    if about:
        rows.append(("data", "about", About.title, about.version))
    return rows if hears else [r for r in rows if r[1] not in ("voice", ModelKind.ASR)]


def settings(v: SettingsView, at, hears=True, about=None):
    lines, group = [], None
    for n, (g, _, label, value) in enumerate(settings_rows(v, hears, about)):
        if g != group:
            lines += [*([""] if group else []), dim(Settings.groups[g])]
            group = g
        lines.append(column(f"{pointer(n == at)} {n + 1:>2}  {label}", value, LABELS + 7))
    return Screen(Settings.title, tuple(lines), list_keys(Settings.change))


def about(it):
    links = (f"{About.update}  {it.latest}", f"{About.github}  {it.repository}") if it.repository else ()
    return Screen(About.title, (About.version.format(version=it.version), *links), {})


def backups(copies, folder, at):
    lines = [dim(Backups.how.format(folder=folder)), "", f"{pointer(at == 0)} 1  {Backups.make}"]
    if copies:
        lines += ["", dim(Backups.earlier)]
        lines += [column(f"{pointer(n == at)} {n + 1}  {Backups.row.format(at=b.at)}",
                         dim(Backups.learned.format(n=b.learned)), LABELS + 14) for n, b in enumerate(copies, 1)]
    return Screen(Backups.title, tuple(lines), list_keys(Backups.restore if at else Common.ok))


def restore_ask(copy):
    return Backups.ask.format(at=copy.at)


def word(found: WordView | None, text):
    """A word of the article looked up in the dictionary."""
    if found is None:
        return ["", Articles.not_found.format(word=text)]
    head = f"{bold(found.item.en)}  {dim(found.item.ipa)}" if found.item.ipa else bold(found.item.en)
    note = Articles.studied[found.studied]
    return ["", head, *(f"{s.pos} {s.zh}".strip() for s in found.senses), *([dim(note)] if note else [])]


def model_label(kind, label):
    return label or (Settings.builtin_llm if kind == ModelKind.LLM else Settings.builtin_asr)


def missing_models(files):
    return [Errors.no_models.format(files="\n".join(files))]


def fetch_ask(left):
    return Screen(Fetching.title, (Fetching.ask.format(size=f"{left / 1e9:.1f}"),), {})


def fetching(have, total):
    return Screen(Fetching.title, (Fetching.going.format(have=f"{have / 1e9:.1f}", total=f"{total / 1e9:.1f}"),), {})


def leaving(w):
    what = Errors.sent_voice if w.kind == ModelKind.ASR else Errors.sent_text
    return Errors.leaves_computer.format(what=what, host=w.host)


def per_day_ask(most):
    return Settings.per_day_ask.format(most=most)


def gapped(text, gap):
    return text.replace(gap, focus(gap), 1) if gap else text


def card_front(item):
    if item.kind != EntryKind.WORD:
        return (bold(item.en),)
    return (bold(item.en), dim(item.ipa)) if item.ipa else (bold(item.en),)


def card_back(item, senses, sentences):
    if item.kind != EntryKind.WORD:
        return ("", item.zh, *((dim(item.note),) if item.note else ()))
    lines = ["", *(f"{s.pos} {s.zh}".strip() for s in senses)] if senses else ["", item.zh]
    for e in sentences[:1]:
        lines += ["", gapped(e.en, e.gap), dim(e.zh)]
    if item.note:
        lines += ["", dim(item.note)]
    return tuple(lines)


def correct_answer(item, confusions):
    lines = ["", bold(item.use_en), item.use_zh]
    if item.kind == EntryKind.WORD and item.use_en != item.en:  # a word practised alone was shown just above
        lines.append(Drill.meaning.format(en=item.en, zh=item.zh))
    if item.note:
        lines.append(dim(item.note))
    lines += [dim(Drill.mix_up.format(en=c.item.en, zh=c.item.zh)) for c in confusions[:2]]
    return lines


def choice(title, progress, item, shown, picked=None, at=0):
    def sign(n, o):
        if not picked:
            return pointer(n == at)
        if o.id == item.id:
            return green("✓")
        return red("✗") if o is picked else " "
    heading = f"{bold(item.en)}  {dim(item.ipa)}" if item.ipa else bold(item.en)
    return Screen(title, (f"{heading}\n", *(f"{sign(n, o)} {n + 1}  {o.zh}" for n, o in enumerate(shown))),
                  {} if picked else {"↑↓": Common.move, "enter": Exercises.pick}, progress)


def typing(title, progress, prompt, answer_line):
    return Screen(title, (f"{bold(prompt)}\n", answer_line), progress=progress)


def typed_result(title, progress, item, prompt, answer, clean):
    shown = item.kind == EntryKind.WORD and answer != item.en  # a word spelt alone already shows with its meaning
    meaning = dim(Drill.meaning.format(en=item.en, zh=item.zh)) if shown else ""
    again = "" if clean else f"\n{dim(item.note + '  ' + Drill.try_again)}"
    return Screen(title, (f"{bold(prompt)}\n", green(f"{answer} ✓"), meaning, again), progress=progress)


def order_line(parts, shuffled, done, missed):
    pool = "   ".join(dim(parts[i]) if i < done else focus(parts[i][0]) + parts[i][1:] for i in shuffled)
    built = green(" ".join(parts[:done]))
    return f"{pool}\n\n{built} {red('✗') if missed else '_'}"


def fill_line(before, gap, after, done_upto, given, missed):
    rest = "".join(c if i in given or not c.isalnum() else "_" for i, c in enumerate(gap) if i > done_upto)
    cursor = red("✗") if missed else blue("_")
    return f"{before}{typed(gap[:done_upto])}{cursor}{rest}{after}"


def say_prompt(title, progress, item):
    return Screen(title, (bold(item.use_zh),), progress=progress)


def translate_prompt(source, progress):
    return Screen(Translate.title, (bold(source),), progress=progress)


def translate_keys(to_english, silent):
    if silent:
        return {"enter": Translate.type, "a": Exercises.show_answer}
    return {"enter": Translate.speak_en if to_english else Translate.speak_zh, "e": Translate.type,
            "a": Exercises.show_answer}


def better_line(better, changed):
    marked = " ".join(green(w) if n in changed else w for n, w in enumerate(better.split()))
    return Translate.better.format(text=marked)


def reference_line(reference):
    return Translate.reference.format(text=reference)


def translated_keys(can_overrule, heard):
    labels = {"enter": Common.next}
    if can_overrule:
        labels["w"] = Exercises.mine_ok
        if heard:
            labels["q"] = Exercises.misheard
    return labels


def translate_end(done, right):
    if not done:
        return Screen(Translate.title, (Translate.nothing,))
    return Screen(Translate.title, (Translate.result.format(done=done, right=right),))


def finish(learned, deck_done):
    lines = [Done.learned.format(n=learned)]
    if deck_done:
        lines.append(Done.deck_done)
    return Screen(Done.title, tuple(lines))


def listening():
    return f"{red('●')} {Input.listening}"


def chat_start(targets, practise=None, topic=None):
    lines = [Chat.targets, *(Chat.target.format(en=en) for en in targets), ""] if targets else []
    about = [*([Chat.topic.format(slot=Memory.slots[topic.slot], value=topic.value,
                                  date=Memory.on.format(date=topic.date) if topic.date else "")] if topic else []),
             *([Chat.practise.format(kind=Memory.kinds[practise])] if practise else [])]
    lines += [*about, ""] if about else []
    return Screen(Chat.title, tuple(lines[:-1]))


def target_used(en):
    return green(Chat.target_used.format(en=en))


def targets_result(used, total):
    return ["", Summary.targets.format(used=used, total=total)]


def you(text):
    return Chat.you.format(text=text)


def pet(name):
    return green(Chat.pet.format(name=name))


def pet_chinese(zh, name):
    return " " * width(Chat.pet.format(name=name)) + dim(in_chinese(zh, name))


def better_now(text):
    return green(Chat.better.format(text=text))


def summary_heading(n):
    return ["", f"{bold(Summary.title)}  {Summary.count.format(n=n)}"]


def more_corrections(n):
    return ["", dim(Summary.more.format(n=n))]


def hint(zh, en):
    """Only the first English words, so the learner still builds the reply."""
    return [Chat.could_say.format(zh=zh), Chat.opening.format(words=" ".join(en.split()[:3]))]


def correction(heard, better, reason=None, zh=None, typed=False):
    said = (Summary.typed if typed else Summary.heard).format(text=heard)
    lines = ["", said, green(Summary.better.format(text=better))]
    if reason is None:
        return lines + [dim(Summary.no_reason)]
    return lines + [Summary.reason.format(text=reason), Summary.zh.format(text=zh)]


def stats(s: StatsView, min_reviews, target, hard_after, at=0):
    memory = s.memory
    plan = Stats.plan.format(due=s.due, new=s.new, minutes=max(1, round(s.minutes))) \
        if s.due or s.new else Stats.all_done
    if s.streak:
        plan += STREAK_GAP + Stats.streak.format(n=s.streak)
    buckets = [green(Stats.strong.format(n=memory["strong"])), Stats.learning.format(n=memory["learning"]),
               blue(Stats.fading.format(n=memory["fading"])), red(Stats.weak.format(n=memory["weak"]))]
    spent = Stats.spent.format(minutes=round(s.spent))
    if s.graded >= min_reviews:
        week = f"{Stats.rate.format(rate=s.recalled / s.graded, target=target)}   {spent}"
    else:
        week = (f"{Stats.counts.format(graded=s.graded, recalled=s.recalled)}   {spent}  "
                f"{dim(Stats.too_few.format(n=min_reviews))}")
    left = Stats.days_left.format(per_day=s.per_day, days=s.days) if s.days else Stats.deck_finished
    deck = f"{Stats.deck_progress.format(deck=s.deck, learned=s.learned, total=s.total)}   {dim(left)}"
    studied = sum(memory.values())
    plain = Stats.plain_none if not studied else \
        Stats.plain.format(n=studied, strong=memory["strong"], fading=memory["fading"]) if memory["fading"] else \
        Stats.plain_steady.format(n=studied, strong=memory["strong"])
    lines = [plain, "", column(Stats.today, plan, STATS_LABELS), column(Stats.deck, deck, STATS_LABELS),
             column(Stats.memory, "   ".join(buckets), STATS_LABELS), column(Stats.week, week, STATS_LABELS)]
    if s.forgotten:
        lines += ["", Stats.forgotten]
        for n, r in enumerate(s.forgotten, 1):
            mixed = "   " + Stats.mixed.format(en=r.mixed) if r.mixed else ""
            lines.append(f"{pointer(n - 1 == at)} {n}  {r.en[:34]:<36}{dim(Stats.misses.format(n=r.misses) + mixed)}")
    on_too_easy = at == len(s.forgotten)
    if s.too_easy:
        lines += ["", f"{pointer(on_too_easy)} {len(s.forgotten) + 1}  {Stats.too_easy.format(n=s.too_easy)}"]
    lines += ["", dim(Stats.legend.format(n=hard_after))]
    listed = s.forgotten or s.too_easy
    keys = list_keys(Stats.open if on_too_easy else Stats.details) if listed else {"esc": Common.back}
    return Screen(Stats.title, tuple(lines), keys)


def too_easy(items, at):
    rows = [f"{pointer(n == at)} {n + 1}  {i.en[:34]:<36}{dim(i.zh[:20])}" for n, i in enumerate(items)]
    return Screen(Stats.too_easy_title, (dim(Stats.too_easy_how), "", *rows), list_keys(Stats.bring_back))


def detail(item, confusions, skills: list[SkillView]):
    lines = [f"{bold(item.en)}  {item.zh}"]
    if item.use_en != item.en:
        lines.append(dim(f"{item.use_en}  {item.use_zh}"))
    lines += [dim(Detail.confused.format(en=c.item.en, zh=c.item.zh, n=c.n)) for c in confusions[:2]]
    marks = {Grade.GOOD: green("✓"), Grade.HARD: blue("~"), Grade.AGAIN: red("✗")}
    for s in skills:
        chances = "  ".join(Detail.chance.format(days=d, chance=v) for d, v in s.points)
        lines += ["", Detail.skill.format(name=Detail.skills[s.skill], lapses=s.lapses, due=s.due),
                  f"{blue(s.curve)}  {chances}",
                  "  ".join(f"{day} {marks[grade]}" for day, grade in s.grades)]
    lines += ["", dim(Detail.legend)]
    return Screen(Detail.title, tuple(lines))


def tech(t, exercises, median):
    turns, first_sound, votes = t.turns, t.first_sound, t.votes
    lines = []
    for kind, name in Tech.voices.items():
        if n := turns.get((kind, 0), 0) + (wrong := turns.get((kind, 1), 0)):
            lines.append(Tech.voice.format(name=name, n=n, wrong=wrong, rate=wrong / n))
    if first_sound:
        lines.append(Tech.latency.format(median=median / 1000, slowest=first_sound[-1] / 1000))
    if n := sum(votes.values()):
        lines.append(Tech.votes.format(n=n, useful=votes.get(Vote.USEFUL, 0) / n,
                                       misheard=votes.get(Vote.MISHEARD, 0) / n,
                                       unneeded=votes.get(Vote.UNNEEDED, 0) / n))
    for o in t.overruled:
        lines.append(Tech.overruled.format(name=Tech.names.get(o.exercise, o.exercise), n=o.n, overruled=o.overruled,
                                           rate=o.overruled / o.n, misheard=o.misheard))
    for r in exercises:
        line = Tech.exercise.format(name=Tech.names.get(r.exercise, r.exercise), n=r.n, seconds=r.ms / 1000)
        lines.append(line if r.exercise == Step.FLASH else line + Tech.clean.format(rate=r.clean))
    for c in t.calls:
        lines.append(Tech.call.format(task=c.task, n=c.n, failed=c.failed, seconds=c.median_ms / 1000))
    return Screen(Tech.title, tuple(lines))


def review_card(e, left):
    lines = [f"{bold(e['en'])}  {dim(e['ipa'] + '  ' + ' '.join(e['pos']))}", green(e["zh"])]
    lines += [f"{s['pos']} {Review.joiner.join(s['zh'])}".strip() for s in e["senses"]]
    for s in e["sentences"]:
        lines += ["", s["en"], dim(s["zh"])]
    if e["note"]:
        lines += ["", Review.note.format(text=e["note"])]
    labels = {"enter": Review.accept, "e": Review.edit, "n": Review.write_note, "x": Review.reject,
              "s": Review.skip, "q": Common.quit}
    return Screen(Review.title, (*lines, "", keys(**labels), dim(Review.left.format(n=left))))


TITLE_WIDTH = 40
ARTICLES_LISTED = 8  # one key each, with the row to paste
READING_ROWS = 9  # rows of a reading screen that are not the article: title bar, the line under it, two of keys
PAD = "  "


def clip(text, columns):
    if width(text) <= columns:
        return text
    while width(text) > columns - 1:
        text = text[:-1]
    return text + "…"


def wrap(text, columns):
    lines, line = [], ""
    for token in re.findall(r"\S+\s*|\s+", text):
        while width(token) > columns:
            room = columns - width(line)
            cut = 0
            while cut < len(token) and width(token[:cut + 1]) <= room:
                cut += 1
            line, token = line + token[:cut], token[cut:]
            lines.append(line.rstrip())
            line = ""
        if width(line + token.rstrip()) > columns:
            lines.append(line.rstrip())
            line = ""
        line += token if line or not token.isspace() else ""
    if line.strip():
        lines.append(line.rstrip())
    return lines


def articles(items: list[Article], at=0):
    lines = [] if items else [Articles.none, ""]
    for n, a in enumerate(items[:ARTICLES_LISTED], 1):
        when = (a.read_at or a.created_at).astimezone().strftime("%m-%d")
        state = when if a.done else Articles.partly.format(done=a.translated, total=a.paragraphs)
        row = f"{pointer(n - 1 == at)} {n}  {clip(a.title, TITLE_WIDTH)}"
        lines.append(column(row, dim(state), TITLE_WIDTH + 7))
    lines.append(f"{pointer(at == len(items))} {len(items) + 1}  {Articles.paste}")
    return Screen(Articles.title, tuple(lines), list_keys(Articles.open if at < len(items) else Articles.paste))


def article_lines(a: Article, paragraphs: list[Paragraph], columns, failed=(), translating=False):
    def missing(p):
        text = Articles.failed if p.n in failed else Articles.translating if translating else Articles.untranslated
        return [dim(line) for line in wrap(text, columns)]
    out = []
    for p in paragraphs:
        en, zh = english(a, p), chinese(a, p)
        lines = []
        if a.view in (ArticleView.BOTH, ArticleView.ENGLISH):
            lines += wrap(en, columns) if en is not None else missing(p)
        if a.view == ArticleView.BOTH:
            lines += [PAD + dim(line) for line in wrap(zh, columns - len(PAD))] if zh is not None else missing(p)
        if a.view == ArticleView.CHINESE:
            lines += wrap(zh, columns) if zh is not None else missing(p)
        if out:
            out.append((p.n, ""))
        out += [(p.n, line) for line in lines]
    return out


def pages(lines, rows):
    found, page = [], []
    for n, line in lines:
        if not page and not line:
            continue
        page.append((n, line))
        if len(page) == rows:
            found.append(page)
            page = []
    return found + [page] if page or not found else found


READING_KEYS = {"down": Articles.next_page, "up": Articles.prev_page, "a": Articles.view, "tab": Articles.read,
                "esc": Common.back}


def article_actions(can_translate, translating):
    if translating:
        return {}
    return ({"go_on": Articles.go_on} if can_translate else {}) | {
        "look_up": Articles.look_up, "retranslate": Articles.retranslate, "rename": Articles.rename,
        "delete": Articles.delete}


def reading_keys(speaks=True):
    return READING_KEYS if speaks else {k: v for k, v in READING_KEYS.items() if k != "tab"}


def article_page(a: Article, page, at, total, actions, lit, speaks=True):
    """Two rows of keys under the article, one of them lit: ←→ moves it, Enter presses it."""
    under = dim(Articles.machine.format(direction=Articles.directions[a.lang], view=Articles.views[a.view]))
    rows = [keys(lit=lit, **labels) for labels in (reading_keys(speaks), actions) if labels]
    return Screen(clip(a.title, TITLE_WIDTH * 2), (under, "", *(line for _, line in page), "", *rows),
                  progress=(at + 1, total))


def fact_line(f):
    return Memory.fact.format(slot=Memory.slots[f.slot], value=f.value,
                              date=Memory.on.format(date=f.date) if f.date else "")


def learned(facts):
    return Memory.learned.format(list=Memory.joiner.join(fact_line(f) for f in facts))


def memory_ask(p):
    if p.observation.status == "ended":
        return Memory.end_ask.format(old=p.fact.value)
    return Memory.replace_ask.format(slot=Memory.slots[p.fact.slot], new=p.observation.value, old=p.fact.value)


def memory_page(facts, waiting, mistakes, at=0):
    if not facts and not waiting:
        lines = [Memory.none]
    else:
        lines = [column(f"{pointer(n - 1 == at)} {n}  {fact_line(f)}",
                        dim(Memory.since.format(since=f"{f.since.astimezone():%Y-%m-%d}", times=f.times)), 42)
                 for n, f in enumerate(facts, 1)]
        if waiting:
            lines += ["", Memory.waiting, *(f"  {memory_ask(p)}" for p in waiting)]
    if mistakes:
        lines += ["", Memory.mistakes.format(list=Memory.list_joiner.join(
            Memory.mistake.format(kind=Memory.kinds[k], n=n) for k, n in mistakes))]
        if waiting:
            lines.append(f"{pointer(at == len(facts))} {len(facts) + 1}  {Memory.confirm}")
    lines += ["", dim(Memory.how)]
    if not facts and not waiting:
        return Screen(Memory.title, tuple(lines), {"esc": Common.back})
    return Screen(Memory.title, tuple(lines), list_keys(Memory.forget if at < len(facts) else Memory.confirm))


def forget_ask(f):
    return Memory.forget_ask.format(value=f.value)


PREVIEW_LINES = 6
PREVIEW_WIDTH = 60


def pasting(preview, text):
    """What has been pasted so far: the start and end of it, and the title and paragraphs it will be saved as."""
    body = [Articles.paste_how, ""]
    if parts := preview(text):
        title, lang, paragraphs = parts
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        shown = lines if len(lines) <= PREVIEW_LINES + 1 else [*lines[:PREVIEW_LINES], "…", lines[-1]]
        size = sum(len(p.split()) if lang == Language.ENGLISH else len(p) for p in paragraphs)
        body += [*(dim(clip(line, PREVIEW_WIDTH)) for line in shown), "",
                 Articles.pasted.format(title=title, lang=Articles.langs[lang], n=len(paragraphs),
                                        size=Articles.sizes[lang].format(n=size))]
    keys = {"enter": Articles.save, "esc": Articles.cancel} if parts else {"esc": Articles.cancel}
    return Screen(Articles.paste, tuple(body), keys)


def delete_ask(title):
    return Articles.delete_ask.format(title=title)
