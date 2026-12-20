import time
from functools import partial

from . import answer as answers, screens, ui
from .practice import Practice
from ..core.rules import Judged, Rating, Step
from ..texts import Exercises as T

PAUSE = 0.35
PAUSE_NOTE = 2.5
HINT_GRACE = 1.0
RATINGS = {"1": Rating.KNEW, "2": Rating.UNSURE, "3": Rating.FORGOT, "report": Rating.REPORTED,
           "known": Rating.KNOWN}
TITLES = {Step.FLASH: (T.study, T.study_review), Step.CHOOSE: (T.choose, ""), Step.ORDER: (T.order, ""),
          Step.FILL: (T.fill, T.fill_review), Step.SAY: (T.say_learn, T.say)}


def card(p: Practice, item):
    front = screens.card_front(item)
    ui.draw(p.screen(*front))
    p.play(item)
    while (k := p.key(screens.KEYS["front"], item=item)) not in ("enter", "known"):
        pass
    if k != "known":
        c = p.round.present(item)
        ui.draw(p.screen(*front, *screens.card_back(item, c.senses, c.sentences)))
        while (k := p.key(screens.KEYS["back"], item=item, phrase=True)) not in RATINGS:
            pass
    if RATINGS[k] == Rating.KNOWN:
        ui.good(T.too_easy_note)
        p.rest(PAUSE)
    return p.round.grade(item, RATINGS[k])


def pick_meaning(p: Practice, item):
    shown = p.round.present(item)
    p.play(item)
    at = 0
    while True:
        k, at = ui.pick(partial(screens.choice, p.title, p.progress, item, shown, None), len(shown), at)
        if k == "enter":
            break
        if k == "esc":
            raise answers.Quit
        if k == "tab":
            p.play(item, asked=True)
    picked = shown[at]
    outcome = p.round.grade(item, picked)
    if not outcome.clean:
        ui.draw(screens.choice(p.title, p.progress, item, shown, picked))
        p.after_wrong(item)
        p.key(screens.KEYS["continue"], item, phrase=True)
    return outcome


def type_out(p: Practice, item, task, prompt, answer, render, labels):
    shown = time.monotonic()
    while not task.finished:
        ui.draw(screens.typing(p.title, p.progress, prompt, render(task.done, task.misses > 0)))
        k = p.key(labels, item, phrase=True)
        if k == "enter":
            # The last question moved on by itself, so an Enter pressed to go on lands here and would cost a hint.
            if time.monotonic() - shown >= HINT_GRACE:
                task.hint()
        elif len(k) == 1:
            task.type(k)
    result = task.result()
    ui.draw(screens.typed_result(p.title, p.progress, item, prompt, answer, result.clean))
    p.play(item, phrase=True)
    p.rest(PAUSE if result.clean else PAUSE_NOTE)
    return p.round.grade(item, result)


def order(p: Practice, item, task=None):
    task = task or p.round.present(item)
    return type_out(p, item, task, item.zh, item.en,
                    lambda done, missed: screens.order_line(task.parts, task.shuffled, done, missed),
                    screens.KEYS["order"])


def fill(p: Practice, item):
    fill_in = p.round.present(item)
    if fill_in.rebuild is not None:
        rebuilt = order(p, item, fill_in.rebuild)
        if not fill_in.goes_on(rebuilt):
            return rebuilt
    task = fill_in.filling

    def render(done, missed):
        return screens.fill_line(task.before, task.gap, task.after, task.spots[done], task.given, missed)
    return type_out(p, item, task, task.prompt, task.text, render, screens.fill_keys(bool(task.given)))


def speak(p: Practice, item):
    ui.draw(screens.say_prompt(p.title, p.progress, item))
    answer = None
    while not answer:
        k = p.key(screens.KEYS["say"])
        if k == "a":
            break
        if k == "enter":
            p.speaker.stop()
            answer, _ = answers.heard(p.ear, p.round.heard)
    said = p.round.judge(item, answer)
    if said.verdict == Judged.UNJUDGED:
        ui.bad(T.unjudged)
    if said.verdict == Judged.RIGHT:
        ui.good(T.right)
        p.rest(PAUSE)
        return p.round.grade(item, said)
    if said.verdict == Judged.ALSO_RIGHT:
        ui.good(T.also_right.format(answer=item.use_en))
        if said.better:
            ui.show(screens.better_line(said.better, said.changed))
        p.key(screens.KEYS["next"], item, phrase=True)
        return p.round.grade(item, said)
    p.after_wrong(item)
    if said.unheard:
        ui.note(T.not_heard.format(words=T.word_joiner.join(said.unheard)))
    k = p.key(screens.KEYS["said" if answer else "next"], item, phrase=True)
    return p.round.grade(item, said, answers.OBJECTIONS.get(k))


VIEWS = {Step.FLASH: card, Step.CHOOSE: pick_meaning, Step.ORDER: order, Step.FILL: fill, Step.SAY: speak}
