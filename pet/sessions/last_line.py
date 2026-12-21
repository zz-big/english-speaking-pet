from ..agent import assist
from ..core.ports import ModelError
from .background import Background


class LastLine:
    """The Chinese of the friend's last line. From intermediate level on, it is made while the learner thinks and
    shown once they have answered: first try to understand, then see whether you did."""

    def __init__(self, models, background: Background, name):
        self.models, self.background, self.name = models, background, name  # name(): the friend's, now
        self.pending = None
        self.shown = False

    def replied(self, text, at_once):
        self.shown = False
        self.pending = None if at_once else self.background.submit(assist.translate_line, self.models, text,
                                                                      self.name())

    def now(self, text):
        """Asked for: made now if it is not ready; None once shown."""
        if self.shown:
            return None
        pending, self.pending = self.pending, None
        try:
            zh = pending.result() if pending else None
        except ModelError:
            zh = None
        zh = zh or assist.translate_line(self.models, text, self.name())
        self.shown = True
        return zh

    def answered(self):
        """Shown once the learner has answered, if it was made meanwhile."""
        pending, self.pending = self.pending, None
        try:
            if pending and (zh := pending.result()):
                self.shown = True
                return zh
        except ModelError:
            pass  # only a help
        return None

    def taken_back(self):
        """It was the reply to the words taken back."""
        self.pending, self.shown = None, False

    def drop(self):
        if self.pending:
            self.pending.cancel()  # the talk is over: the checks for the summary go first
