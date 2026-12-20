from . import screens, ui
from ..core.ports import Problem
from ..texts import Common, Input


class Ear:
    def __init__(self, ear):
        self.ear = ear

    @property
    def asr_ms(self):
        return self.ear.asr_ms

    @property
    def released_at(self):
        return self.ear.released_at

    def listen(self, chinese=False):
        recording = self.ear.begin()
        if not hasattr(recording, "stop"):
            return report(recording)
        try:
            ui.key(screens.listening())
        except BaseException:
            recording.cancel()
            raise
        return report(self.ear.end(recording, chinese))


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
        ui.show(Input.not_heard)
    return heard.text
