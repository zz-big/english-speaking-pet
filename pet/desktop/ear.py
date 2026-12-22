from ..core.ports import Heard, Problem
from ..sessions.pacing import LONGEST
from ..texts import Common, Input
from .page import Page


class Cancelled(Exception):
    pass


class Ear:
    """Listening from the page's microphone button: recording runs until the learner lets go of it or presses it again
    (the page sends "stop"), or for as long as an answer may be; the view shown hears "listening" on and off."""

    def __init__(self, ear, page: Page):
        self.ear, self.page = ear, page

    def listen(self, chinese=False, *, advance=False) -> Heard:
        def wait():
            self.page.add({"kind": "listening", "on": True})
            action = self.page.wait("stop", "folded", "cancel_recording", timeout=LONGEST)
            if action and action.name != "stop":
                raise Cancelled
            if action is None:
                self.page.note(Input.longest.format(n=LONGEST))
            self.page.add({"kind": "recognizing"})
        heard = None
        try:
            heard = self.ear.listen(wait, chinese)
        except Cancelled:
            return Heard()
        finally:
            if not (advance and heard and heard.text):
                self.page.add({"kind": "listening", "on": False})
        return self.report(heard)

    def report(self, heard: Heard):
        if heard.noisy:
            self.page.note(Input.noisy)
        if heard.problem == Problem.NO_MODEL:
            self.page.note(Common.no_model, "bad")
        elif heard.problem == Problem.NO_MICROPHONE:
            self.page.note(Input.no_microphone + (f"\n{heard.detail}" if heard.detail else ""), "bad")
        elif heard.problem == Problem.NOT_HEARD:
            self.page.note(Input.faint if heard.asr_ms is None else Input.not_heard)
        return heard
