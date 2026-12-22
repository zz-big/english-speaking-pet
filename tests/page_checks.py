"""Run by test_page.py. The page is shown real views; what it sends back is kept instead of acted on."""
import json
import os
import sys
import threading
import time
import types
import unittest
from dataclasses import replace
from pathlib import Path

import webview

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pet.core.model import Item, Settings  # noqa: E402
from pet.core.rules import DayStep, EntryKind  # noqa: E402
from pet.desktop import views  # noqa: E402
from pet.desktop.window import WEB  # noqa: E402
from pet.sessions.chat import ChatView  # noqa: E402

FIELD = "document.querySelector('#view .field input')"
MIC = "document.querySelector('#view .mic')"
SOON = 5  # seconds
ITEM = Item("w:lend", EntryKind.WORD, "lend", "借出", "Lend me a pen.", "借我一支笔。", "Lend")


class Checks(unittest.TestCase):
    page = None  # the window
    sent = []

    def setUp(self):
        self.receive(putAway=False)
        self.receive(frame=views.frame(Settings()))
        self.receive(view=views.message("", [], []))
        self.receive(open=True)
        self.chat()
        self.js("document.querySelector('.switch .glyph') && document.querySelector('#view .field') "
                "&& document.querySelector('.switch').click()")  # talking, not typing
        self.sent.clear()

    def js(self, code):
        return self.page.evaluate_js(code)

    def receive(self, **message):
        self.js(f"app.receive({json.dumps(message)})")

    def chat(self, *said):
        view = ChatView((), None, None, 0, 0, "Hi!", "Taotao")
        self.receive(view=views.chat(view, [views.line("pet", "Hi!"), *(views.line("", s) for s in said)], [], False))

    def names(self):
        return [name for name, _ in self.sent if name not in ("fit", "demand")]

    def expect(self, *names):
        end = time.monotonic() + SOON
        while self.names() != list(names) and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(0.1)  # and nothing after them
        self.assertEqual(self.names(), list(names))

    def pointer(self, target, kind):
        self.js(f"{target}.dispatchEvent(new PointerEvent('{kind}', {{bubbles: true}}))")

    def listening(self, on=True):
        self.receive(event={"kind": "listening", "on": on})

    def folded(self):
        return self.js("document.body.classList.contains('folded')")

    def test_a_draft_outlives_a_hint_but_not_being_sent(self):
        self.js("document.querySelector('.switch').click()")
        self.js(f"{FIELD}.value = 'I think that'")
        self.chat("a hint")
        self.assertEqual(self.js(f"{FIELD}.value"), "I think that")
        self.js(f"{FIELD}.dispatchEvent(new KeyboardEvent('keydown', {{key: 'Enter', bubbles: true}}))")
        self.expect("answer")
        self.chat("a reply")
        self.assertEqual(self.js(f"{FIELD}.value"), "")

    def test_typing_a_letter_key_works_with_option_held_and_says_so(self):
        def key(code, typed, **held):
            event = json.dumps({"code": code, "key": typed, "bubbles": True, "cancelable": True, **held})
            return self.js(f"!{FIELD}.dispatchEvent(new KeyboardEvent('keydown', {event}))")  # whether it was taken
        shown = "getComputedStyle(document.querySelector('#view .buttons kbd.letter'), '::before').content"
        self.assertEqual(self.js(shown), "none")
        self.js("document.querySelector('.switch').click()")
        self.assertEqual(self.js(shown), '"\u2325"')
        self.assertFalse(key("KeyR", "r"))  # typed
        self.assertFalse(key("KeyG", "\u00a9", altKey=True))  # no button's
        self.assertFalse(key("KeyR", "r", altKey=True, ctrlKey=True))  # AltGr
        self.assertTrue(key("KeyR", "\u00ae", altKey=True))
        self.assertTrue(key("KeyA", "\u00e5", altKey=True))
        self.expect("hint", "translate")

    def test_the_keys_named_while_typing_fit_their_row(self):
        self.js("document.querySelector('.switch').click()")
        for system in ("mac", ""):
            self.js(f"document.body.classList.toggle('mac', {json.dumps(bool(system))})")
            over = self.js("""(() => { const row = document.querySelector('#view .buttons .small');
                return Math.max(...[...row.children].map((b) => b.getBoundingClientRect().right))
                  - row.getBoundingClientRect().right; })()""")
            self.assertLessEqual(over, 0.5, system)
        self.js("document.body.classList.add('mac')")

    def test_put_away_it_folds_and_the_microphone_stops(self):
        self.pointer(MIC, "pointerdown")
        self.listening()
        self.receive(quiet=True, putAway=True)
        self.expect("talk", "stop")
        self.assertTrue(self.folded())
        self.assertFalse([value for name, value in self.sent if name == "demand"][-1][1])  # the models may go
        self.receive(quiet=False, putAway=False)
        self.assertTrue(self.folded())  # the cat alone comes back
        self.receive(open=True)
        self.assertFalse(self.folded())

    def test_a_held_microphone_stops_wherever_it_is_let_go(self):
        for where in (MIC, "document.body"):
            with self.subTest(where=where):
                self.sent.clear()
                self.pointer(MIC, "pointerdown")
                self.listening()
                time.sleep(0.5)
                self.pointer(where, "pointerup")
                self.expect("talk", "stop")
                self.listening(False)
                self.pointer(where, "pointerup")  # of some other press
                self.expect("talk", "stop")

    def test_paste_keeps_the_first_paragraph_unless_selected(self):
        for checked in (False, True):
            self.sent.clear()
            self.receive(view=views.pasting())
            self.js("document.querySelector('textarea').value = 'Title\\n\\nText.'")
            if checked:
                self.js("document.querySelector('button.check').click()")
                self.expect("preview")
            self.js("document.querySelector('textarea').dispatchEvent(new KeyboardEvent('keydown', "
                    "{key:'Enter',ctrlKey:true,bubbles:true}))")
            self.expect(*(["preview"] if checked else []), "paste")
            for name, value in self.sent:
                if name in ("paste", "preview"):
                    self.assertEqual(value, {"text": "Title\n\nText.", "titleOnly": checked})

    def test_a_pressed_microphone_stops_at_the_next_press(self):
        for _ in range(2):
            self.pointer(MIC, "pointerdown")
            self.listening()
            self.pointer(MIC, "pointerup")
        self.expect("talk", "stop")

    def test_a_held_microphone_stops_though_the_page_was_drawn_again_meanwhile(self):
        self.pointer(MIC, "pointerdown")
        time.sleep(0.5)
        self.chat("the reply before has ended")
        self.pointer("document.body", "pointerup")
        self.expect("talk", "stop")

    def test_a_double_click_or_a_held_key_does_not_answer_the_next_question(self):
        def ask():
            self.receive(view=views.choice("", (0, 2), ITEM, [ITEM, ITEM, ITEM]))

        def click(detail):
            self.js("document.querySelector('#view .choices button').dispatchEvent("
                    f"new MouseEvent('click', {{bubbles: true, detail: {detail}}}))")

        def key(repeat):
            self.js("document.body.dispatchEvent(new KeyboardEvent('keydown', "
                    f"{{key: '1', bubbles: true, repeat: {json.dumps(repeat)}}}))")
        for press, first, second in ((click, 1, 2), (key, False, True)):
            with self.subTest(press=press.__name__):
                self.sent.clear()
                ask()
                press(first)
                ask()
                press(second)
                self.expect("pick")
                time.sleep(0.3)
                press(first)
                self.expect("pick", "pick")

    def key(self, name, **more):
        event = json.dumps({"key": name, "bubbles": True, "cancelable": True, **more})
        self.js(f"document.body.dispatchEvent(new KeyboardEvent('keydown', {event}))")

    def test_an_input_methods_enter_does_not_send(self):
        self.js("document.querySelector('.switch').click()")
        self.js(f"{FIELD}.value = 'wo xiang'")
        for code in (229, 13):
            self.expect()
            self.js(f"{FIELD}.dispatchEvent(new KeyboardEvent('keydown', "
                    f"{{key: 'Enter', keyCode: {code}, bubbles: true}}))")
        self.expect("answer")

    def test_a_steps_end_drawn_while_folded_goes_no_further(self):
        self.receive(front=False)
        self.sent.clear()
        ahead = types.SimpleNamespace(day_done=False, step=DayStep.CHAT, day=None)
        self.receive(view=views.onward("", [], ahead, "", 3))
        self.expect("back")

    def test_a_page_gone_back_to_is_where_it_was_left(self):
        rows = [views.option(str(n), f"row {n}") for n in range(40)]

        def listed():
            self.receive(view=views.pick("", [("", rows)], place="stats"))
            return self.js("[document.getElementById('main').scrollTop, "
                           "[...document.querySelectorAll('#view .option')].findIndex((o) => o.matches('.lit'))]")
        self.receive(view=views.message("", [], []) | {"place": "home"})
        self.assertEqual(listed(), [0, 0])
        for _ in range(30):
            self.key("ArrowDown")
        self.receive(view=views.message("", [], []))
        top, row = listed()
        self.assertGreater(top, 0)
        self.assertEqual(row, 30)
        self.receive(view=views.message("", [], []) | {"place": "home"})
        self.assertEqual(listed(), [0, 0])

    def test_the_cats_menu_closes_with_esc_and_when_the_learner_turns_away(self):
        shown = "!document.getElementById('menu').hidden"
        self.receive(front=False)
        for close in (lambda: self.key("Escape"), lambda: self.receive(front=False)):
            self.js("document.getElementById('pet').dispatchEvent(new MouseEvent('contextmenu', {bubbles: true}))")
            self.assertTrue(self.js(shown))
            close()
            self.assertFalse(self.js(shown))
            self.assertTrue(self.folded())

    def test_right_wrong_and_lit_options_stand_out_in_the_strip(self):
        def borders():
            return self.js("[...document.querySelectorAll('#view .choices .option')]"
                           ".map((o) => getComputedStyle(o).borderTopColor)")
        others = [replace(ITEM, id=str(n), zh=str(n)) for n in range(2)]
        self.receive(view=views.choice("", (0, 2), ITEM, [ITEM, *others]))
        self.assertTrue(self.js("document.body.classList.contains('strip')"))
        self.assertEqual(len(set(borders())), 2)
        self.receive(view=views.choice("", (0, 2), ITEM, [ITEM, *others], others[0]))
        self.assertEqual(len(set(borders())), 3)

    def test_it_folds_when_the_learner_turns_away_unless_it_is_listening(self):
        self.receive(front=False)
        self.assertTrue(self.folded())
        self.receive(front=True)
        self.assertFalse(self.folded())
        self.listening()
        self.receive(front=False)
        self.assertFalse(self.folded())


def act(name, value=None):
    Checks.sent.append((name, value))


def run():
    code = 1
    try:
        Checks.page.events.loaded.wait(20)
        end = time.monotonic() + SOON
        while ("ready", None) not in Checks.sent and time.monotonic() < end:
            time.sleep(0.02)
        result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
        code = 0 if result.wasSuccessful() and result.testsRun else 1
    finally:
        sys.stderr.flush()
        os._exit(code)


if __name__ == "__main__":
    Checks.page = webview.create_window("", url=str(WEB / "index.html"), hidden=True, width=480, height=520)
    Checks.page.expose(act)
    giving_up = threading.Timer(60, os._exit, (2,))
    giving_up.daemon = True
    giving_up.start()
    webview.start(run)
