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
        self.restore_platform()
        for mac, prefix in ((False, '"Alt+"'), (True, '"\u2325"')):
            self.js(f"document.body.classList.toggle('mac', {json.dumps(mac)})")
            self.assertEqual(self.js(shown), prefix)
        self.assertFalse(key("KeyR", "r"))  # typed
        self.assertFalse(key("KeyG", "\u00a9", altKey=True))  # no button's
        self.assertFalse(key("KeyR", "r", altKey=True, ctrlKey=True))  # AltGr
        self.assertTrue(key("KeyR", "\u00ae", altKey=True))
        self.assertTrue(key("KeyA", "\u00e5", altKey=True))
        self.expect("hint", "translate")

    def test_the_keys_named_while_typing_fit_their_row(self):
        self.js("document.querySelector('.switch').click()")
        self.restore_platform()
        for system in ("mac", ""):
            self.js(f"document.body.classList.toggle('mac', {json.dumps(bool(system))})")
            over = self.js("""(() => { const row = document.querySelector('#view .buttons .small');
                return Math.max(...[...row.children].map((b) => b.getBoundingClientRect().right))
                  - row.getBoundingClientRect().right; })()""")
            self.assertLessEqual(over, 0.5, system)

    def restore_platform(self):
        mac = self.js("document.body.classList.contains('mac')")
        self.addCleanup(self.js, f"document.body.classList.toggle('mac', {json.dumps(mac)})")

    def test_breathing_and_late_quizzes_follow_visibility_on_both_platforms(self):
        self.restore_platform()
        reduced = self.js("matchMedia('(prefers-reduced-motion: reduce)').matches")
        animation = "getComputedStyle(document.getElementById('cat')).animationName"
        scale = "document.getElementById('cat').style.transform"
        for mac in (True, False):
            self.js(f"document.body.classList.toggle('mac', {json.dumps(mac)})")
            self.receive(front=False)
            self.receive(quiet=True, putAway=False)
            self.assertTrue(self.folded())
            self.assertEqual(self.js(animation), "cat-breathing" if mac and not reduced else "none")
            self.assertEqual(bool(self.js(scale)), not mac and not reduced)
            self.receive(quiet=True, putAway=True)
            self.receive(quiz={"en": "Hello", "zh": "", "buttons": []})
            self.assertTrue(self.js("document.getElementById('quiz').hidden"))
            self.assertEqual(self.js(animation), "none")
            self.assertEqual(self.js(scale), "")
            self.receive(quiet=False, putAway=False)
            self.assertEqual(self.js(animation), "cat-breathing" if mac and not reduced else "none")
            self.assertEqual(bool(self.js(scale)), not mac and not reduced)
            self.receive(open=True)
            self.assertFalse(self.folded())

    def test_tray_pauses_the_cat_and_keeps_a_draft(self):
        self.js("document.querySelector('.switch').click()")
        self.js(f"{FIELD}.value = 'Still here'")
        for _ in range(2):
            self.receive(quiet=True, putAway=True)
            self.assertTrue(self.folded())
            self.assertEqual(self.js("document.getElementById('cat').style.transform"), "")
            self.assertTrue(self.js("document.body.classList.contains('put-away')"))
            self.receive(quiet=False, putAway=False)
            self.assertFalse(self.js("document.body.classList.contains('put-away')"))
            self.receive(open=True)
            self.assertEqual(self.js(f"{FIELD}.value"), "Still here")
            self.assertEqual(self.js("document.getElementById('cat').style.transform"), "")

    def test_put_away_it_folds_and_the_microphone_stops(self):
        self.pointer(MIC, "pointerdown")
        self.listening()
        self.receive(quiet=True, putAway=True)
        self.expect("talk", "cancel_recording")
        self.listening(False)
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

    def test_paste_shows_its_choice_without_scrolling(self):
        self.receive(view=views.pasting())
        below = "document.querySelector('%s').getBoundingClientRect().bottom"
        self.receive(event={"kind": "preview", "text": "《Title》 · 英文 · 2 段 · 2 词"})
        self.assertLessEqual(self.js(below % ".body > p:last-child"),
                             self.js("document.querySelector('#view .buttons').getBoundingClientRect().top"))
        self.assertGreaterEqual(self.js("document.querySelector('textarea').offsetHeight"), 120)

    def test_spoken_translation_keeps_the_controls_until_the_result(self):
        self.receive(view=views.translate_prompt("Hello", (1, 3), False, False))
        self.js("window.originalButtons = Array.from(document.querySelectorAll('#view button')); true")
        self.pointer(MIC, "pointerdown")
        self.listening()
        self.pointer(MIC, "pointerdown")
        self.receive(event={"kind": "recognizing"})
        self.receive(loading="wait")
        self.receive(loading="")
        for correct in (False, True):
            event = views.translating("Hi", True, correct=correct)
            self.receive(event=event)
            self.listening(False)
            self.receive(event={"kind": "recognizing"})
            self.assertTrue(self.js("originalButtons.every(b => b.isConnected && b.offsetHeight && b.disabled)"))
            self.assertEqual(self.js(f"{MIC}.querySelector('.say').textContent"), event["status"])
            self.assertIn("Hi", self.js("document.querySelector('.feedback').innerText"))
            self.js("document.body.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}))")
            self.js("document.body.dispatchEvent(new KeyboardEvent('keydown', {key:'a', bubbles:true}))")
        self.expect("talk", "stop")
        self.receive(view=views.translate_prompt("Goodbye", (2, 3), False, False))
        time.sleep(.5)
        self.assertTrue(self.js("document.querySelector('#loading').hidden"))
        self.assertFalse(self.js("document.querySelector('#notes').childElementCount"))
        self.assertFalse(self.js(f"{MIC}.disabled"))
        self.assertEqual(self.js("document.querySelector('.feedback').textContent"), "")

    def test_stopping_shows_recognition_before_the_server_answers(self):
        def enter():
            self.js("document.body.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}))")

        enter()
        self.listening()
        enter()
        self.assertEqual(self.js(f"{MIC}.querySelector('.say').textContent"), views.App.recognizing)
        enter()
        self.receive(event={"kind": "recognizing"})
        self.assertFalse(self.js(f"{MIC}.classList.contains('on')"))
        self.expect("talk", "stop")
        self.listening(False)
        self.receive(event={"kind": "said", "text": "Hi!"})
        self.assertIn(views.App.thinking, self.js("document.querySelector('.log').textContent"))
        self.assertEqual(self.js("""document.querySelector('.log [role=status]').getBoundingClientRect().left
            - document.querySelector('.said.pet').getBoundingClientRect().left"""), 0)  # on the friend's side
        self.receive(event={"kind": "reply"})
        self.assertIn(views.App.thinking, self.js("document.querySelector('.log').textContent"))
        self.assertFalse(self.js("!!document.querySelector('.said.pet p:empty')"))
        self.receive(event={"kind": "sentence", "text": "Hello!"})
        self.assertEqual(self.js("document.querySelector('.said.pet:last-child').textContent"), "Hello!")
        self.assertNotIn(views.App.thinking, self.js("document.querySelector('.log').textContent"))

    def test_second_enter_during_startup_stops_once(self):
        for _ in range(3):
            self.js("document.body.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', bubbles:true}))")
        self.listening()
        self.expect("talk", "cancel_recording")
        self.assertFalse(self.js(f"{MIC}.classList.contains('on')"))
        self.listening(False)

    def test_cancel_ignores_late_events_and_allows_a_fresh_recording(self):
        self.key("Enter")
        self.key("Enter")
        self.receive(event={"kind": "recognizing"})
        self.listening()
        self.assertFalse(self.js(f"{MIC}.matches('.on, .starting')"))
        self.assertNotEqual(self.js(f"{MIC}.querySelector('.say').textContent"), views.App.recognizing)
        self.listening(False)
        self.key("Enter")
        self.listening()
        self.assertTrue(self.js(f"{MIC}.classList.contains('on')"))
        self.key("Enter")
        self.listening(False)
        self.expect("talk", "cancel_recording", "talk", "stop")

    def test_folding_during_startup_cancels_even_if_the_button_was_held(self):
        self.pointer(MIC, "pointerdown")
        self.js("document.getElementById('fold').click()")
        self.listening()
        time.sleep(.45)
        self.pointer("document.body", "pointerup")
        self.listening(False)
        self.expect("talk", "cancel_recording")

    def test_translation_errors_clear_on_typing_and_long_answers_scroll_above_the_controls(self):
        view = views.translate_prompt("A sentence. " * 6, (0, 5), False, False)
        self.receive(view=view)
        self.receive(note={"text": "Please retry", "tone": "bad"})
        self.js("document.querySelector('.switch').click()")
        self.assertNotIn("Please retry", self.js("document.querySelector('#view').innerText"))
        self.js("document.querySelector('.switch').click()")
        top = f"{MIC}.getBoundingClientRect().top"
        before = self.js(top)
        self.receive(note={"text": "Noise detected", "tone": ""})
        self.receive(event=views.translating("A long answer. " * 18, True))
        self.assertAlmostEqual(self.js(top), before, delta=1)
        self.assertTrue(self.js("document.querySelector('.translation-text').scrollTop > 0"))
        self.assertLessEqual(self.js(f"{MIC}.getBoundingClientRect().bottom"),
                             self.js("document.querySelector('.buttons').getBoundingClientRect().top") + 1)

    def test_a_pressed_microphone_stops_at_the_next_press(self):
        for _ in range(2):
            self.pointer(MIC, "pointerdown")
            self.listening()
            self.pointer(MIC, "pointerup")
        self.expect("talk", "stop")

    def test_second_enter_during_a_chat_redraw_cancels_the_pending_start(self):
        self.key("Enter")
        self.chat("the previous reply")
        self.key("Enter")
        self.listening()
        self.expect("talk", "cancel_recording")
        self.assertFalse(self.js(f"{MIC}.classList.contains('on')"))
        self.listening(False)

    def test_interrupted_pointer_cancels_instead_of_submitting(self):
        self.pointer(MIC, "pointerdown")
        self.listening()
        self.pointer("document.body", "pointercancel")
        self.expect("talk", "cancel_recording")
        self.listening(False)

    def test_a_held_microphone_stops_though_the_page_was_drawn_again_meanwhile(self):
        self.pointer(MIC, "pointerdown")
        self.listening()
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

    def test_calibration_progress_follows_the_card_and_disappears(self):
        try:
            self.receive(tuning=views.tuning(1, 4, 30))
            self.assertTrue(self.js("!document.getElementById('tuning').hidden"))
            self.assertEqual(self.js("document.querySelector('#tuning .bar i').style.width"), "25%")
            self.assertEqual(self.js("document.getElementById('tuning').parentElement.id"), "bubble")
            self.receive(front=False)
            self.assertTrue(self.folded())
            self.assertTrue(self.js("document.getElementById('tuning').parentElement === document.body"))
            self.receive(front=True)
            self.assertFalse(self.folded())
            self.assertEqual(self.js("document.getElementById('tuning').parentElement.id"), "bubble")
        finally:
            self.receive(tuning=None)
        self.assertTrue(self.js("document.getElementById('tuning').hidden"))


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
