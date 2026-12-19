"""Listening in the terminal: recording runs until a key is pressed; what went wrong is said on screen."""
from . import screens, ui
from ..texts import Common, Input


class Ear:
    """Wraps services.ear.Ear (built in app.py)."""

    def __init__(self, ear):
        self.ear = ear

    @property
    def asr_ms(self):
        return self.ear.asr_ms

    @property
    def released_at(self):
        return self.ear.released_at

    def listen(self, chinese=False):
        """Return the transcript, or None if nothing usable was said. English unless `chinese`."""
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
    """Say what went wrong, if anything; return the text."""
    if heard.noisy:
        ui.note(Input.noisy)
    if heard.problem == "no_model":
        ui.bad(Common.no_model)
    elif heard.problem == "no_microphone":
        ui.bad(Input.no_microphone)
        if heard.detail:
            ui.note(heard.detail)
    elif heard.problem == "not_heard":
        ui.show(Input.not_heard)
    return heard.text
