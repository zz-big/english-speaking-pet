import queue
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Action:
    name: str
    value: object = None
    view: int = 0  # shown when it was taken


class Leave(Exception):
    """The learner went to another page, or pressed Esc where nothing else takes it."""

    def __init__(self, to, up=False):
        super().__init__(to)
        self.to, self.up = to, up  # up: by going back, not to this page by name


OF_ITS_VIEW = ("pick", "vote")  # mean nothing, or something else, on the view after


class Closed(Exception):
    """The window was closed: every page unwinds, running its clean-up."""


class Page:
    """The window as the page drivers see it. They show views and add events to the view shown; the learner's actions
    come back in order. The drivers run on one thread and wait for actions there, as the terminal's drivers wait for
    keys; the window's side only puts actions in and takes messages out."""

    def __init__(self, send):
        self._send = send
        self.starting = False
        self._inputs = queue.Queue()
        self._speech = threading.Lock()
        self._interruption = None
        self.speaker = None
        self.framed = self.shown = self.pet_state = None
        self._views = 0
        self._loads, self._loading = 0, threading.Lock()
        self.waiting = ""  # for a model
        self.tuning_state = None
        self.aside = {}  # actions taken on the way, whatever page waits, e.g. the folded pet's questions

    # The window's side.

    def put(self, name, value=None):
        action = Action(name, value, self._views)
        if self.speaker and name in ("talk", "answer", "go", "back", "end", "closed"):
            with self._speech:
                self._interruption = action
                self.speaker.stop()
        self._inputs.put(action)

    def narrate(self, speaker, text):
        # Replies can still be streaming while the next turn waits in the input queue.
        with self._speech:
            if self._interruption is None:
                speaker.say(text)

    def loading(self, text, on):
        """`text` stands in the header while any model is waited for, whichever threads wait."""
        with self._loading:
            self._loads += 1 if on else -1
            self.waiting = text if self._loads else ""
            self._send({"loading": self.waiting})

    def replay(self):
        """What a page loaded again needs to show where the learner is."""
        return [{"frame": self.framed}, {"pet": self.pet_state}, {"view": self.shown}, {"loading": self.waiting},
                {"tuning": self.tuning_state}]

    def tuning(self, state):
        self.tuning_state = state
        self._send({"tuning": state})

    # The drivers' side.

    def frame(self, frame):
        """The window around the views: see views.frame."""
        self.framed = frame
        self._send({"frame": frame})

    def open(self):
        """Opens the bubble, as when the learner clicks the pet."""
        self._send({"open": True})

    def pet(self, state):
        self.pet_state = state
        self._send({"pet": state})

    def show(self, view):
        self.shown = view
        self._views += 1
        self._send({"view": view})

    def add(self, event):
        self._send({"event": event})

    def note(self, text, tone=""):
        self._send({"note": {"text": text, "tone": tone}})

    def quiz(self, quiz):
        """A question by the folded pet, or its answer: see views.quiz."""
        self._send({"quiz": quiz})

    def busy(self, on=True):
        """The app is thinking, e.g. a model is judging: until the next view, or until it is told otherwise."""
        self._send({"busy": on})

    def wait(self, *names, timeout=None) -> Action | None:
        """The next of the actions named (any, when none are), or None once `timeout` seconds pass. Going to a page
        raises Leave, closing the window Closed; Esc raises Leave home unless "back" is named."""
        end = None if timeout is None else time.monotonic() + timeout
        while True:
            try:
                action = self._inputs.get(timeout=None if end is None else max(0.0, end - time.monotonic()))
            except queue.Empty:
                return None
            with self._speech:
                if action is self._interruption:
                    self._interruption = None
            if action.name == "closed":
                raise Closed
            if action.name in OF_ITS_VIEW and action.view != self._views:
                continue
            if action.name in self.aside:
                self.aside[action.name](action.value)
                continue
            if action.name == "go" and self.starting:  # from the menu bar, before there is a page to go to
                continue
            if action.name == "go":
                raise Leave(action.value)
            if action.name == "back" and "back" not in names:
                raise Leave("home", up=True)
            if not names or action.name in names:
                return action

    def poll(self, *names) -> Action | None:
        return self.wait(*names, timeout=0) if not self._inputs.empty() else None
