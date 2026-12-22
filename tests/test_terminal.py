"""The terminal's own input and output."""
import contextlib
import datetime as dt
import io
import os
import types
import unittest
from unittest import mock

from pet.cli import menu, ui, view
from pet.cli.ear import Ear
from pet.core.ports import Heard
from pet.sessions.pacing import LONGEST
from pet.texts import Input
from pet.voice.say import SayVoice
from support import Sessions, StoreCase


class Reading(unittest.TestCase):
    def test_esc_stops_a_paragraph_half_translated(self):
        from pet.cli import articles as cli_articles
        from pet.core.model import Article, Paragraph
        from pet.sessions.articles import Rendered, RenderKind
        closed, pieces = [], iter(["Hal", "f of it", " and the rest"])

        def rendered():
            try:
                for piece in pieces:
                    yield Rendered(RenderKind.PIECE, 0, piece)
                yield Rendered(RenderKind.DONE, 0, "never got to")
            finally:
                closed.append(True)
        article = Article(1, "Title", "en", dt.datetime(2026, 12, 19, tzinfo=dt.timezone.utc))
        page = cli_articles.Page(types.SimpleNamespace(
            open=lambda article_id: (article, [Paragraph(0, "A long paragraph.")]),
            translate=lambda article_id: rendered()), 1, SayVoice(mute=True))
        keys = iter([None, None, "esc"])  # as it starts, then after each piece
        with mock.patch.object(ui, "key", lambda *a, **k: next(keys)), mock.patch.object(page, "draw"):
            self.assertFalse(page.translate())
        self.assertEqual((closed, next(pieces)), ([True], " and the rest"))  # stopped after the second piece
        self.assertFalse(page.open.translating)


class FillIn(unittest.TestCase):
    """A line left empty under the friend's words is filled in later, however much was written since."""

    def run_in_terminal(self, columns, steps):
        out = io.StringIO()
        size = os.terminal_size((columns, 24))
        with mock.patch.object(ui, "TTY", True), mock.patch("shutil.get_terminal_size", lambda: size), \
                contextlib.redirect_stdout(out):
            steps()
        return out.getvalue()

    def test_filled_in_above_what_followed(self):
        def steps():
            ui.transcript("Taotao：How was your weekend?")
            spot = ui.reserve()
            ui._out("[回车说话] ", end="")  # the chat prompt
            ui._out()  # the key's echo
            ui.transcript("你：    I went hiking with my friends in the hills.")  # 48 columns: wraps once at 40
            ui.fill(spot, "        你周末过得怎么样？")
        self.assertTrue(self.run_in_terminal(40, steps).endswith("\0337\033[4A\r        你周末过得怎么样？\0338"))

    def test_written_here_after_a_new_screen(self):
        def steps():
            spot = ui.reserve()
            ui.frame("new screen")
            ui.fill(spot, "你好")
        self.assertTrue(self.run_in_terminal(80, steps).endswith("你好\n"))


class Pasting(unittest.TestCase):
    def test_the_text_in_what_the_terminal_sent(self):
        table = {  # what the terminal sent: the text
            "\x1b[200~Title\r\rFirst line\rsecond line\x1b[201~": "Title\n\nFirst line\nsecond line",
            "\x1b[200~One\r\nTwo\x1b[201~": "One\nTwo",  # Windows line ends
            "\x1b[200~Pasted\x1b[201~ and typed": "Pasted and typed",
            "typo\x7f\x7fpe": "type",
            "\x1b[Aup\x1b[Bdown": "updown",  # arrow keys are not text
            "\x1b[200~日常对话\x1b[201~": "日常对话",
            "": "",
        }
        for raw, text in table.items():
            self.assertEqual(ui.pasted(raw), text, raw)
        whole = "\x1b[200~Split mark\x1b[201~"
        self.assertEqual(ui.pasted(whole[:3]), "")  # a mark cut between two reads shows nothing yet
        self.assertEqual(ui.pasted(whole), "Split mark")  # and is whole once read again


class KeyRow(unittest.TestCase):
    def test_a_row_narrows_to_fit_on_one_line(self):
        labels = {"enter": "说话", "t": "看中文", "esc": "结束"}
        table = {  # room: the row
            80: "[回车] 说话  [t] 看中文  [Esc] 结束",
            30: "说话  看中文  结束",
            12: "‹ 说话 ›",
        }
        for room, row in table.items():
            self.assertEqual(ui.fitted(labels, "enter", "", room), row, room)
        self.assertEqual(ui.fitted(labels, "t", "", 12), "‹ 看中文 ›")
        asked = ui.fitted({"esc": "取消", "y": "删除"}, "esc", "删除《Why We Sleep》？  ", 20)
        self.assertTrue(asked.startswith("删除《") and asked.endswith("…‹ 取消 ›"), asked)
        self.assertLess(view.width(asked), 20)


class Listening(unittest.TestCase):
    def test_a_forgotten_microphone_stops_by_itself(self):
        for key, notes in (("enter", []), (None, [Input.longest.format(n=LONGEST)])):
            with self.subTest(key=key), mock.patch.object(ui, "key", return_value=key) as pressed, \
                    mock.patch.object(ui, "note") as note, mock.patch.object(ui, "transcript"):
                heard = Ear(types.SimpleNamespace(listen=lambda wait, _: wait() or Heard("Hi.", asr_ms=5))).listen()
                self.assertEqual(pressed.call_args.kwargs["timeout"], LONGEST)
                self.assertEqual((heard.text, [c.args[0] for c in note.call_args_list]), ("Hi.", notes))


class Lines(unittest.TestCase):
    def test_a_line_piped_by_windows_powershell(self):
        with mock.patch("builtins.input", return_value="\ufeffy\r"):
            self.assertEqual(ui.line("?"), "y")


class Decks(StoreCase):
    """Picking a deck from the list."""

    def test_deck_is_picked_by_its_number_among_all(self):
        answers = iter(["0", "x", "2"])  # not a deck number twice; then the exam deck, after the everyday one
        with mock.patch.object(ui, "key", lambda *a, **k: next(answers)), mock.patch.object(ui, "draw"):
            menu.pick_deck(Sessions(self.records).setting())
        self.assertEqual(self.records.settings.load().deck, "cet4")

    def test_moving_down_picks_the_next_deck_and_esc_keeps_it(self):
        answers = iter(["down", "enter"])
        with mock.patch.object(ui, "key", lambda *a, **k: next(answers)), mock.patch.object(ui, "draw"):
            menu.pick_deck(Sessions(self.records).setting())
        self.assertEqual(self.records.settings.load().deck, "cet4")
        with mock.patch.object(ui, "key", lambda *a, **k: "esc"), mock.patch.object(ui, "draw"):
            menu.pick_deck(Sessions(self.records).setting())
        self.assertEqual(self.records.settings.load().deck, "cet4")

    def test_an_empty_answer_keeps_the_deck(self):
        with mock.patch.object(ui, "key", lambda *a, **k: "esc"), mock.patch.object(ui, "draw"):
            menu.pick_deck(Sessions(self.records).setting())
        self.assertEqual(self.records.settings.load().deck, "daily")


if __name__ == "__main__":
    unittest.main()
