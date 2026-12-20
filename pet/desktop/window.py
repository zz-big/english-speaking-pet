import json
import os
import signal
import threading
from pathlib import Path

import webview
from webview.window import FixPoint

from .ear import Ear
from .menu import Sitting
from .page import Closed, Page
from ..sessions.factory import Sessions
from ..texts import Common, Menu

WEB = Path(__file__).resolve().parent / "web"
FOLDED = (190, 190)  # the pet, with room above it for what it says
OPENED = (390, 680)  # the bubble, the pet at its foot
MARGIN = 24


class Desktop:
    """The app's window: a pet that sits on the desktop, opening into a bubble where the web page draws what the page
    drivers show; its clicks and keys come back as actions. The drivers run on a thread of their own, so the window
    stays responsive while a model works. Folding, opening and moving the window are its own business, not the
    drivers'."""

    def __init__(self):
        self.page = Page(self._send)
        self.window = None
        self.opened = False
        self.pet_at = None  # where the folded window is, kept as it moves
        self._lock = threading.Lock()  # the drivers' thread and the window's threads both send
        self._ready = self._shut = False
        self._waiting = []  # sent before the page could take it
        self._stops = self._take_signals()

    def loading(self):
        self.page.note(Common.loading)

    def run(self, sessions: Sessions, ear, speaker):
        setting = sessions.setting()
        self.pet_at = self._on_screen(setting.pet_at())
        self.window = webview.create_window(Menu.title, url=str(WEB / "index.html"), width=FOLDED[0],
                                            height=FOLDED[1], x=self.pet_at[0], y=self.pet_at[1], frameless=True,
                                            transparent=True, on_top=True, easy_drag=False, resizable=False)
        self.window.expose(self.act)
        self.window.events.closed += self._closed
        self.window.events.moved += self._moved
        driver = threading.Thread(target=self._drive, args=(sessions, ear, speaker), daemon=True)
        if self._stops is not None:
            threading.Thread(target=self._stop_on_signal, daemon=True).start()
        webview.start(driver.start)
        driver.join(timeout=10)  # its clean-up: the chat's background work, the voice
        setting.place_pet(*self.pet_at)  # here, on the thread the database was opened on

    @staticmethod
    def _on_screen(at):
        """`at` when the pet would be seen there, otherwise the bottom right corner of the main screen."""
        screens = webview.screens
        if at and any(s.x <= at[0] <= s.x + s.width - FOLDED[0] and s.y <= at[1] <= s.y + s.height - FOLDED[1]
                      for s in screens):
            return at
        s = screens[0]
        return s.x + s.width - FOLDED[0] - MARGIN, s.y + s.height - FOLDED[1] - MARGIN * 3

    def _moved(self, x, y):
        if self.opened:  # the pet is at the window's foot, on the right
            x, y = x + OPENED[0] - FOLDED[0], y + OPENED[1] - FOLDED[1]
        self.pet_at = (x, y)

    def _open(self):
        if self.opened:
            return
        self.opened = True
        x, y = self.pet_at
        self.window.resize(*OPENED, fix_point=FixPoint.SOUTH | FixPoint.EAST)
        left, top = x + FOLDED[0] - OPENED[0], y + FOLDED[1] - OPENED[1]
        s = next((s for s in webview.screens if s.x <= x < s.x + s.width and s.y <= y < s.y + s.height),
                 webview.screens[0])
        if left < s.x or top < s.y:  # near the screen's edge the bubble would hang off it: all moves in
            self.window.move(max(left, s.x), max(top, s.y))

    def _fold(self):
        if not self.opened:
            return
        self.opened = False
        self.window.resize(*FOLDED, fix_point=FixPoint.SOUTH | FixPoint.EAST)

    @staticmethod
    def _take_signals():
        """While the window is open, the toolkit's loop holds the main thread, the only one where Python runs signal
        handlers: a hang-up, terminate or Ctrl+C would wait for ever and the model servers would outlive the app.
        Whichever thread takes one, its number is written to a pipe at once, and a thread reading it closes the
        window, which ends the app the usual way. Windows has no hang-up; there the job app.py sets up ends the
        servers."""
        if not hasattr(signal, "SIGHUP"):
            return None
        read, write = os.pipe()
        os.set_blocking(write, False)
        signal.set_wakeup_fd(write)
        for stop in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
            signal.signal(stop, lambda *_: None)  # the pipe does the work
        return read

    def _stop_on_signal(self):
        os.read(self._stops, 1)
        self.window.destroy()

    def act(self, name, value=None):
        """Called by the page: "ready" once it has loaded, otherwise an action for the drivers."""
        if name == "ready":
            self._loaded()
        elif name == "open":
            self._open()
        elif name == "fold":
            self._fold()
        elif name == "quit":
            self.window.destroy()
        else:
            self.page.put(name, value)

    def _closed(self):
        with self._lock:
            self._ready, self._shut = False, True
        self.page.put("closed")

    def _drive(self, sessions, ear, speaker):
        try:
            Sitting(self.page, sessions, Ear(ear, self.page), speaker).run()
        except Closed:
            pass
        finally:
            if not self._shut:  # the drivers stopped on their own, by an error: the app ends with them
                self.window.destroy()

    def _loaded(self):
        with self._lock:
            waiting, self._waiting = self._waiting, []
            self._ready = True
            for message in waiting or [m for m in self.page.replay() if None not in m.values()]:
                self._evaluate(message)

    def _send(self, message):
        with self._lock:
            if self._ready:
                self._evaluate(message)
            else:
                self._waiting.append(message)

    def _evaluate(self, message):
        self.window.evaluate_js(f"app.receive({json.dumps(message, ensure_ascii=False)})")
