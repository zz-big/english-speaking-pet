"""How each screen is laid out. Features pass data in; wording comes from texts, styles from ui.

Each function returns a view.Screen, or lines for screens that scroll (chat, results).
Change a screen here and tests/test_screens.py shows every place it appears.
"""
import datetime as dt
import re

from ..texts import (Add, Articles, Chat, Common, Detail, Done, Drill, Errors, Exercises, Input, Menu, Review,
                    Settings, Stats, Summary, Tech, Translate)
from .ui import blue, bold, dim, focus, green, keys, red, typed
from .view import Screen, column, width
from ..core.model import Article, Paragraph
from ..sessions.articles import chinese, english
from ..sessions.views import MenuView, SettingsView, SkillView, StatsView

LABELS = 12  # values in menus start at this column
STATS_LABELS = 8
STREAK_GAP = " " * 10


# Keys that answer a screen, in the order they are shown. Space is Enter everywhere, so hints name only Enter.
# Keys that work on every practice screen (Tab plays it again, Esc leaves) are listed once, in the main menu.

# Fixed key sets by screen; the functions below build those that vary. Treat them as read only.
KEYS = {
    "front": {"enter": Exercises.show_meaning},
    "back": {"enter": Exercises.knew, "2": Exercises.unsure, "3": Exercises.forgot},
    "next": {"enter": Common.next},
    "said": {"enter": Common.next, "k": Exercises.misheard, "o": Exercises.mine_ok},
    "continue": {"enter": Common.go_on},
    "order": {Exercises.first_letter: Exercises.order_how, "enter": Exercises.hint},
    "say": {"enter": Exercises.speak, "s": Exercises.show_answer},
    "vote": {"enter": Summary.add, "k": Summary.misheard, "n": Summary.fine},
    "chat": ({"enter": Chat.talk, "t": Chat.translate, "i": Chat.type, "h": Chat.hint},
             {"tab": Chat.again, "k": Chat.undo, "esc": Chat.end}),
    "stop": {"enter": Chat.stop_yes, "esc": Chat.stop_no},
}


def choice_keys(n):
    return {f"1-{n}": Exercises.pick}


def fill_keys(given):
    return {Exercises.letters: Exercises.type_it_given if given else Exercises.type_it, "enter": Exercises.hint_one}


def finish_keys(more):
    labels = {"enter": Done.more.format(n=more) if more else Common.to_menu}
    if more:
        labels["esc"] = Common.back
    return labels


# menu and settings

def main_menu(v: MenuView):
    """Each item is numbered by its place and named by its Menu text."""
    study = Menu.joiner.join(text.format(n=n) for n, text in ((v.new, Menu.new), (v.due, Menu.review)) if n)
    notes = {"study": dim(study or Menu.all_done), "test": dim(Menu.tests.format(n=v.tests)) if v.tests else "",
             "articles": dim(clip(v.article, TITLE_WIDTH)) if v.article else ""}
    lines = []
    for n, name in enumerate(v.items, 1):
        lines.append(column(f"{n}  {getattr(Menu, name)}", notes.get(name, ""), LABELS + 3))
        if name == "study":
            left = Menu.days_left.format(days=v.days) if v.days else Menu.deck_finished
            lines.append("   " + dim(Menu.deck_line.format(deck=v.deck, learned=v.learned, total=v.total, left=left)))
    return Screen(Menu.title, (
        *lines, "",
        column(f"m  {Menu.silent}", dim(Menu.on if v.silent else Menu.off), LABELS + 3),
        f"q  {Menu.quit}", "", dim(Menu.common_keys), ""))


def decks(groups, current, first=False):
    """Every deck, numbered, under its goal (a goal heading only when there are several)."""
    rows, n = [], 0
    for shelf, group in groups:
        if len(groups) > 1:
            rows.append(dim(shelf))
        for d in group:
            n += 1
            mark = "  " + Settings.deck_current if d.id == current else ""
            rows.append(column(f"{n:>2}  {d.title}", f"{dim(d.note)}{mark}", 18))
        rows.append("")
    head = (Menu.first_run, "") if first else ()
    return Screen(Menu.welcome if first else Settings.deck, (*head, *rows))


def options_line(title, labels):
    """A one-line question in a menu: the title, then its keys."""
    return f"{title}  {keys(**labels)}"


def settings(v: SettingsView):
    rows = [(Settings.deck, f"{v.deck}  {dim(v.deck_note)}"),
            (Settings.per_day, Settings.per_day_value.format(n=v.per_day) + dim(Settings.per_day_note)),
            (Settings.chat_level, Settings.chat_levels[v.chat_level]),
            (Settings.speed, Settings.speeds[v.speed]),
            (Settings.correct, Settings.timings[v.timing]),
            (Settings.voice, Settings.voice_states[v.silent])]
    if v.models:
        rows += [(Settings.llm, model_label("llm", v.models[0])), (Settings.asr, model_label("asr", v.models[1]))]
    return Screen(Settings.title, (*(column(f"{n}  {label}", value, LABELS + 3)
                                     for n, (label, value) in enumerate(rows, 1)), ""))


def model_label(kind, label):
    """How settings names a model; "" is the built-in one."""
    return label or (Settings.builtin_llm if kind == "llm" else Settings.builtin_asr)


def missing_models(files):
    return [Errors.no_models.format(files="\n".join(files))]


def leaving(w):
    """Where data goes when a model is not on this computer."""
    return Errors.leaves_computer.format(what=Errors.sent_voice if w.kind == "asr" else Errors.sent_text, host=w.host)


def per_day_ask(most):
    return Settings.per_day_ask.format(most=most)


def settings_keys(rows):
    return {f"1-{rows}": Settings.change, "esc": Common.back}


# learning

def gapped(text, gap):
    """The text with the part to remember highlighted."""
    return text.replace(gap, focus(gap), 1) if gap else text


def card_front(item):
    """A card before it is turned: the English alone."""
    if item.kind != "word":
        return (bold(item.en),)
    return (bold(item.en), dim(item.ipa)) if item.ipa else (bold(item.en),)


def card_back(item, senses, sentences):
    """What turning the card shows: the meanings, and the word in a sentence."""
    if item.kind != "word":
        return ("", item.zh, *((dim(item.note),) if item.note else ()))
    lines = ["", *(f"{s.pos} {s.zh}".strip() for s in senses)] if senses else ["", item.zh]
    for e in sentences[:1]:
        lines += ["", gapped(e.en, e.gap), dim(e.zh)]
    if item.note:
        lines += ["", dim(item.note)]
    return tuple(lines)


def correct_answer(item, confusions):
    """Shown after a wrong answer: the right one and what it is easily mixed up with."""
    lines = ["", bold(item.use_en), item.use_zh]
    if item.kind == "word" and item.use_en != item.en:  # a word practised alone was shown just above
        lines.append(Drill.meaning.format(en=item.en, zh=item.zh))
    if item.note:
        lines.append(dim(item.note))
    lines += [dim(Drill.mix_up.format(en=c.item.en, zh=c.item.zh)) for c in confusions[:2]]
    return lines


def choice(title, progress, item, shown, picked=None):
    """The meanings to choose from; after a wrong pick the right one is ticked and the pick crossed."""
    def sign(o):
        if picked and o.id == item.id:
            return green("✓")
        return red("✗") if o is picked else " "
    heading = f"{bold(item.en)}  {dim(item.ipa)}" if item.ipa else bold(item.en)
    return Screen(title, (f"{heading}\n", *(f"{sign(o)} {n}  {o.zh}" for n, o in enumerate(shown, 1))),
                  progress=progress)


def typing(title, progress, prompt, answer_line, hints):
    return Screen(title, (f"{bold(prompt)}\n", answer_line), hints, progress)


def typed_result(title, progress, item, prompt, answer, clean):
    shown = item.kind == "word" and answer != item.en  # a word spelt alone already shows with its meaning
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


def translate_prompt(source, progress, to_english, silent):
    if silent:
        labels = {"enter": Translate.type, "s": Exercises.show_answer}
    else:
        labels = {"enter": Translate.speak_en if to_english else Translate.speak_zh, "i": Translate.type,
                  "s": Exercises.show_answer}
    return Screen(Translate.title, (bold(source),), labels, progress)


def better_line(better, changed):
    """A better wording, its changed words marked."""
    marked = " ".join(green(w) if n in changed else w for n, w in enumerate(better.split()))
    return Translate.better.format(text=marked)


def reference_line(reference):
    return Translate.reference.format(text=reference)


def translated_keys(can_overrule, heard):
    labels = {"enter": Common.next}
    if can_overrule:
        labels["o"] = Exercises.mine_ok
        if heard:
            labels["k"] = Exercises.misheard
    return labels


def translate_end(done, right):
    if not done:
        return Screen(Translate.title, (Translate.nothing,))
    return Screen(Translate.title, (Translate.result.format(done=done, right=right),))


def finish(learned, deck_done):
    """The end of a round of studying. Its keys are asked for separately, since they change with what is left."""
    lines = [Done.learned.format(n=learned)]
    if deck_done:
        lines.append(Done.deck_done)
    return Screen(Done.title, tuple(lines))


# listening

def listening():
    """The prompt while recording."""
    return f"{red('●')} {Input.listening}"


# chat

def chat_help():
    return [keys(**labels) for labels in KEYS["chat"]]


def chat_start(targets):
    """The chat's opening screen: what to try to use, then the keys."""
    lines = [Chat.targets, *(Chat.target.format(en=en) for en in targets), ""] if targets else []
    return Screen(Chat.title, (*lines, *chat_help()))


def target_used(en):
    return green(Chat.target_used.format(en=en))


def targets_result(used, total):
    return ["", Summary.targets.format(used=used, total=total)]


def chat_prompt():
    return dim(Chat.prompt) + " "


def stop_ask():
    return f"{Chat.stop}  {keys(**KEYS['stop'])}"


def you(text):
    return Chat.you.format(text=text)


def pet():
    return green(Chat.pet)


def pet_chinese(zh):
    """The Chinese of the friend's line, under its English."""
    return " " * width(Chat.pet) + dim(zh)


def better_now(text):
    return green(Chat.better.format(text=text))


def summary_heading(n):
    return ["", f"{bold(Summary.title)}  {Summary.count.format(n=n)}"]


def more_corrections(n):
    return ["", dim(Summary.more.format(n=n))]


def hint(zh, en):
    """A suggested reply: the Chinese, and only the first English words so the learner still builds it."""
    return [Chat.could_say.format(zh=zh), Chat.opening.format(words=" ".join(en.split()[:3]))]


def correction(heard, better, reason=None, zh=None):
    lines = ["", Summary.heard.format(text=heard), green(Summary.better.format(text=better))]
    if reason is None:
        return lines + [dim(Summary.no_reason)]
    return lines + [Summary.reason.format(text=reason), Summary.zh.format(text=zh)]


# statistics

def stats(s: StatsView, min_reviews, target, hard_after):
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
    lines = [column(Stats.today, plan, STATS_LABELS), column(Stats.deck, deck, STATS_LABELS),
             column(Stats.memory, "   ".join(buckets), STATS_LABELS), column(Stats.week, week, STATS_LABELS)]
    if s.forgotten:
        lines += ["", Stats.forgotten]
        for n, r in enumerate(s.forgotten, 1):
            mixed = "   " + Stats.mixed.format(en=r.mixed) if r.mixed else ""
            lines.append(f"{n}  {r.en[:34]:<36}{dim(Stats.misses.format(n=r.misses) + mixed)}")
    lines += ["", dim(Stats.legend.format(n=hard_after))]
    details = {"1-9": Stats.details} if s.forgotten else {}
    return Screen(Stats.title, tuple(lines), {**details, "esc": Common.back})


def detail(item, confusions, skills: list[SkillView]):
    lines = [f"{bold(item.en)}  {item.zh}"]
    if item.use_en != item.en:
        lines.append(dim(f"{item.use_en}  {item.use_zh}"))
    lines += [dim(Detail.confused.format(en=c.item.en, zh=c.item.zh, n=c.n)) for c in confusions[:2]]
    marks = {"good": green("✓"), "hard": blue("~"), "again": red("✗")}
    for s in skills:
        chances = "  ".join(Detail.chance.format(days=d, chance=v) for d, v in s.points)
        lines += ["", Detail.skill.format(name=Detail.skills[s.skill], lapses=s.lapses, due=s.due),
                  f"{blue(s.curve)}  {chances}",
                  "  ".join(f"{day} {marks[grade]}" for day, grade in s.grades)]
    lines += ["", dim(Detail.legend)]
    return Screen(Detail.title, tuple(lines), {"p": Detail.practise, "esc": Common.back})


def tech(t, exercises, median):
    turns, first_sound, votes = t.turns, t.first_sound, t.votes
    chat, drill = (turns.get((k, 0), 0) + turns.get((k, 1), 0) for k in ("chat", "drill"))
    wrong = turns.get(("chat", 1), 0) + turns.get(("drill", 1), 0)
    lines = [Tech.voice.format(chat=chat, drill=drill, wrong=wrong)]
    if first_sound:
        lines.append(Tech.latency.format(median=median / 1000, slowest=first_sound[-1] / 1000))
    if votes:
        lines.append(Tech.votes.format(useful=votes.get("useful", 0), misheard=votes.get("misheard", 0),
                                       unneeded=votes.get("unneeded", 0)))
    for r in exercises:
        line = Tech.exercise.format(name=Tech.names.get(r.exercise, r.exercise), n=r.n, seconds=r.ms / 1000)
        lines.append(line if r.exercise == "flash" else line + Tech.clean.format(rate=r.clean))
    return Screen(Tech.title, tuple(lines))


def review_card(e, left):
    """One draft word of the dictionary, for a person to check: its meanings and sentences."""
    lines = [f"{bold(e['en'])}  {dim(e['ipa'] + '  ' + ' '.join(e['pos']))}", green(e["zh"])]
    lines += [f"{s['pos']} {Review.joiner.join(s['zh'])}".strip() for s in e["senses"]]
    for s in e["sentences"]:
        lines += ["", s["en"], dim(s["zh"])]
    if e["note"]:
        lines += ["", Review.note.format(text=e["note"])]
    labels = {"enter": Review.accept, "e": Review.edit, "n": Review.write_note, "x": Review.reject,
              "s": Review.skip, "q": Common.quit}
    return Screen(Review.title, (*lines, "", keys(**labels), dim(Review.left.format(n=left))))


def add_phrase():
    return Screen(Add.title)



# articles

TITLE_WIDTH = 40  # columns a title takes in a list
ARTICLES_LISTED = 9  # one key each
READING_ROWS = 8  # rows of a reading screen that are not the article: title bar, the line under it, keys
PAD = "  "  # a translation sits under its paragraph, indented by this


def clip(text, columns):
    """Text cut to fit `columns`, with … when cut."""
    if width(text) <= columns:
        return text
    while width(text) > columns - 1:
        text = text[:-1]
    return text + "…"


def wrap(text, columns):
    """Lines of at most `columns`: English breaks between words, Chinese anywhere."""
    lines, line = [], ""
    for token in re.findall(r"\S+\s*|\s+", text):
        while width(token) > columns:  # longer than a line: Chinese, or a long word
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


def articles(items: list[Article]):
    """The learner's articles, most recently read first."""
    if not items:
        return Screen(Articles.title, (Articles.none,), {"p": Articles.paste, "esc": Common.back})
    lines = []
    for n, a in enumerate(items[:ARTICLES_LISTED], 1):
        when = dt.datetime.fromisoformat(a.read_at or a.created_at).astimezone().strftime("%m-%d")
        state = when if a.done else Articles.partly.format(done=a.translated, total=a.paragraphs)
        lines.append(column(f"{n}  {clip(a.title, TITLE_WIDTH)}", dim(state), TITLE_WIDTH + 5))
    shown = min(len(items), ARTICLES_LISTED)
    return Screen(Articles.title, tuple(lines), {f"1-{shown}" if shown > 1 else "1": Articles.open,
                                                  "p": Articles.paste, "esc": Common.back})


def article_lines(a: Article, paragraphs: list[Paragraph], columns, failed=(), translating=False):
    """The article as read in its view, wrapped to `columns`: (paragraph number, line) pairs, a gap between
    paragraphs. English comes first, Chinese text or translation under it, dimmed and indented."""
    def missing(p):
        text = Articles.failed if p.n in failed else Articles.translating if translating else Articles.untranslated
        return [dim(line) for line in wrap(text, columns)]
    out = []
    for p in paragraphs:
        en, zh = english(a, p), chinese(a, p)
        lines = []
        if a.view in ("both", "en"):
            lines += wrap(en, columns) if en is not None else missing(p)
        if a.view == "both":
            lines += [PAD + dim(line) for line in wrap(zh, columns - len(PAD))] if zh is not None else missing(p)
        if a.view == "zh":
            lines += wrap(zh, columns) if zh is not None else missing(p)
        if out:
            out.append((p.n, ""))
        out += [(p.n, line) for line in lines]
    return out


def pages(lines, rows):
    """The lines split into pages of `rows`; a page does not start with a gap."""
    found, page = [], []
    for n, line in lines:
        if not page and not line:
            continue
        page.append((n, line))
        if len(page) == rows:
            found.append(page)
            page = []
    return found + [page] if page or not found else found


def article_page(a: Article, page, at, total, can_translate):
    """One page of an article, with what can be done on it."""
    views = " ".join(bold(f"[{text}]") if view == a.view else dim(text) for view, text in Articles.views.items())
    under = dim(Articles.machine.format(direction=Articles.directions[a.lang]))
    labels = ({"enter": Articles.next_page} if at + 1 < total else {}) | ({"b": Articles.prev_page} if at else {}) \
        | {"v": Articles.view, "tab": Articles.read, "esc": Common.back}
    more = ({"t": Articles.go_on} if can_translate else {}) | {"r": Articles.retranslate, "e": Articles.rename,
                                                               "d": Articles.delete}
    return Screen(clip(a.title, TITLE_WIDTH * 2), (f"{under}   {views}", "", *(line for _, line in page), "",
                                                   keys(**more)), labels, (at + 1, total))


def delete_ask(title):
    return Articles.delete_ask.format(title=title)
