from . import screens, ui
from ..core.ports import Heard, Problem
from ..sessions.pacing import LONGEST
from ..texts import Common, Input


class Ear:
    def __init__(self, ear):
        self.ear = ear

    def listen(self, chinese=False) -> Heard:
        def wait():
            if ui.key(screens.listening(), timeout=LONGEST) is None:
                ui.transcript()  # the line the key would have ended
                ui.note(Input.longest.format(n=LONGEST))
        return report(self.ear.listen(wait, chinese))


def report(heard):
    if heard.noisy:
        ui.note(Input.noisy)
    if heard.problem == Problem.NO_MODEL:
        ui.bad(Common.no_model)
    elif heard.problem == Problem.NO_MICROPHONE:
        ui.bad(Input.no_microphone)
        if heard.detail:
            ui.note(heard.detail)
    elif heard.problem == Problem.NOT_HEARD:
        ui.show(Input.faint if heard.asr_ms is None else Input.not_heard)
    return heard
