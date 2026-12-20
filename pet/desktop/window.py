import json
import os
import signal
import sys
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
FOLDED = (64, 52)  # the cat alone, with room for its badge
LARGEST = (480, 520)
MARGIN = 24


class Desktop:
    """The app's window: a cat that sits on the desktop, with a strip or a small panel beside it where the web page
    draws what the page drivers show; its clicks and keys come back as actions. The drivers run on a thread of their
    own, so the window stays responsive while a model works. The page asks for the size of what it shows; the window
    grows and shrinks from its bottom right corner, where the cat is, so the cat stays put."""

    def __init__(self):
        self.page = Page(self._send)
        self.window = None
        self.size = FOLDED
        self.corner = None  # the window's bottom right corner on the screen, kept as it moves
        self._lock = threading.Lock()  # the drivers' thread and the window's threads both send
        self._ready = self._shut = False
        self._waiting = []  # sent before the page could take it
        self._stops = self._take_signals()

    def loading(self):
        self.page.note(Common.loading)

    def run(self, sessions: Sessions, ear, speaker):
        if sys.platform == "darwin":
            _take_first_click()
        setting = sessions.setting()
        self.corner = self._on_screen(setting.pet_at())
        x, y = self.corner[0] - FOLDED[0], self.corner[1] - FOLDED[1]
        self.window = webview.create_window(Menu.title, url=str(WEB / "index.html"), width=FOLDED[0],
                                            height=FOLDED[1], x=x, y=y, frameless=True, transparent=True,
                                            on_top=True, easy_drag=False, resizable=False)
        self.window.expose(self.act)
        self.window.events.closed += self._closed
        self.window.events.moved += self._moved
        driver = threading.Thread(target=self._drive, args=(sessions, ear, speaker), daemon=True)
        if self._stops is not None:
            threading.Thread(target=self._stop_on_signal, daemon=True).start()
        webview.start(driver.start)
        driver.join(timeout=10)  # its clean-up: the chat's background work, the voice
        setting.place_pet(*self.corner)  # here, on the thread the database was opened on

    @staticmethod
    def _on_screen(corner):
        """`corner` when the cat would be seen there, otherwise near the bottom right of the main screen."""
        screens = webview.screens
        if corner and any(s.x + FOLDED[0] <= corner[0] <= s.x + s.width
                          and s.y + FOLDED[1] <= corner[1] <= s.y + s.height for s in screens):
            return corner
        s = screens[0]
        return s.x + s.width - MARGIN, s.y + s.height - MARGIN * 3

    def _moved(self, x, y):
        self.corner = (x + self.size[0], y + self.size[1])

    def _fit(self, size):
        """The page's size for what it shows; near a screen's edge the window moves in to show all of it."""
        w, h = (max(FOLDED[i], min(LARGEST[i], int(size[i]))) for i in range(2))
        if (w, h) == self.size:
            return
        right, bottom = self.corner
        self.size = (w, h)
        self.window.resize(w, h, fix_point=FixPoint.SOUTH | FixPoint.EAST)
        s = next((s for s in webview.screens if s.x < right <= s.x + s.width and s.y < bottom <= s.y + s.height),
                 webview.screens[0])
        if right - w < s.x or bottom - h < s.y:
            self.window.move(max(right - w, s.x), max(bottom - h, s.y))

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
        elif name == "fit":
            self._fit(value)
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


def _take_first_click():
    # On macOS a click on a window that is not in front only brings it forward, so the cat would need two clicks.
    import objc
    from webview.platforms.cocoa import BrowserView

    def acceptsFirstMouse_(self, event):
        return True

    objc.classAddMethods(BrowserView.WebKitHost, [
        objc.selector(acceptsFirstMouse_, selector=b"acceptsFirstMouse:", signature=b"Z@:@")])
