"""Each exercise on screen: shows it, reads the keys and hands the answer to its logic (pet/sessions/exercises).

A new exercise type needs a view here, registered by its name in VIEWS, and its round titles in TITLES.
"""
from . import answer as answers, screens, ui
from .practice import Practice
from ..sessions.exercises import EXERCISES, REPORTED, RIGHT
from ..sessions.exercises.say import Say
from ..texts import Exercises as T

PAUSE = 0.35  # seconds a right answer stays on screen; any key skips it
PAUSE_NOTE = 2.5  # the same when there were mistakes and a note is shown
RATINGS = {"enter": "knew", "1": "knew", "2": "unsure", "3": "forgot"}  # Space or Enter: knew it
REPORT = "!"
# Round titles by exercise: (as a learning step or new cards, as a review or due cards)
TITLES = {"flash": (T.study, T.study_review), "choose": (T.choose, ""), "order": (T.order, ""),
          "fill": (T.fill, T.fill_review), "say": (T.say_learn, T.say)}


def card(p: Practice, item):
    """Study a card: the English first, a key shows the meaning, and the learner says how well they knew it."""
    front = screens.card_front(item)
    ui.draw(p.screen(*front, labels=screens.KEYS["front"]))
    p.play(item)
    while p.key(item=item) != "enter":
        pass
    back = screens.card_back(item, *p.round.exercise.back(item))
    ui.draw(p.screen(*front, *back, labels=screens.KEYS["back"]))
    while (k := p.key(item=item, phrase=True)) not in (*RATINGS, REPORT):
        pass
    return REPORTED if k == REPORT else p.round.exercise.rate(RATINGS[k])


def pick_meaning(p: Practice, item):
    shown = p.round.exercise.options(item)
    ui.draw(screens.choice(p.title, p.progress, item, shown))
    p.play(item)
    k = p.key(screens.choice_keys(len(shown)), item)
    while not (k.isdigit() and 1 <= int(k) <= len(shown)):
        k = p.key(item=item)
    picked = shown[int(k) - 1]
    outcome = p.round.exercise.pick(item, picked)
    if outcome is not RIGHT:
        ui.draw(screens.choice(p.title, p.progress, item, shown, picked))
        p.after_wrong(item)
        p.key(screens.KEYS["continue"], item, phrase=True)
    return outcome


def type_out(p: Practice, item, task, prompt, answer, render, labels):
    """Shared by order and fill: `render(done, missed)` gives the answer line so far."""
    while not task.finished:
        ui.draw(screens.typing(p.title, p.progress, prompt, render(task.done, task.misses > 0), labels))
        task.press(p.key(item=item, letters=True, phrase=True))
    result = task.result()
    ui.draw(screens.typed_result(p.title, p.progress, item, prompt, answer, result.clean))
    p.play(item, phrase=True)
    p.rest(PAUSE if result.clean else PAUSE_NOTE)
    return result


def order(p: Practice, item):
    task = EXERCISES["order"].task(item)
    return type_out(p, item, task, item.zh, item.en,
                    lambda done, missed: screens.order_line(task.parts, task.shuffled, done, missed),
                    screens.KEYS["order"])


def fill(p: Practice, item):
    fill_ = p.round.exercise
    if fill_.rebuild_first(item):
        rebuilt = order(p, item)  # rebuild it first, then write it
        if rebuilt.grade == "again":
            return rebuilt
    task = fill_.task(item)

    def render(done, missed):
        return screens.fill_line(task.before, task.gap, task.after, task.spots[done], task.given, missed)
    return type_out(p, item, task, task.prompt, task.text, render, screens.fill_keys(bool(task.given)))


def speak(p: Practice, item):
    """Say the English for the Chinese; another wording with the same meaning is fine too."""
    ui.draw(screens.say_prompt(p.title, p.progress, item))
    answer = turn = None
    while not answer:
        k = p.key(screens.KEYS["say"])
        if k == "s":
            break
        if k == "enter":
            p.speaker.stop()
            answer, turn = answers.heard(p.ear, p.round.heard)
    said = p.round.exercise.judge(item, answer)
    if said.verdict == "unjudged":
        ui.bad(T.unjudged)
    if said.verdict == "right":
        ui.good(T.right)
        p.rest(PAUSE)
        return RIGHT
    if said.verdict == "also_right":  # another wording, or the meaning right with a slip: shown fixed
        ui.good(T.also_right.format(answer=item.use_en))
        if said.better:
            ui.show(screens.better_line(said.better, said.changed))
        p.key(screens.KEYS["next"], item, phrase=True)
        return RIGHT
    p.after_wrong(item)
    if said.unheard:
        ui.note(T.not_heard.format(words=T.word_joiner.join(said.unheard)))
    k = p.key(screens.KEYS["said" if answer else "next"], item, phrase=True)
    if answer and k == "k":
        p.round.misheard(turn)
    return Say.outcome(said, disputed=k in ("k", "o"))


VIEWS = {"flash": card, "choose": pick_meaning, "order": order, "fill": fill, "say": speak}
