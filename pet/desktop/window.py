import json
import os
import signal
import threading
from pathlib import Path

import webview

from .ear import Ear
from .menu import Sitting
from .page import Closed, Page
from ..sessions.factory import Sessions
from ..texts import Common, Menu

WEB = Path(__file__).resolve().parent / "web"


class Desktop:
    """The app's window: the web page draws what the page drivers show, and its clicks and keys come back as
    actions. The drivers run on a thread of their own, so the window stays responsive while a model works."""

    def __init__(self):
        self.page = Page(self._send)
        self.window = None
        self._lock = threading.Lock()  # the drivers' thread and the window's threads both send
        self._ready = self._shut = False
        self._waiting = []  # sent before the page could take it
        self._stops = self._take_signals()

    def loading(self):
        self.page.note(Common.loading)

    def run(self, sessions: Sessions, ear, speaker):
        self.window = webview.create_window(Menu.title, url=str(WEB / "index.html"), width=420, height=660,
                                            min_size=(360, 520))
        self.window.expose(self.act)
        self.window.events.closed += self._closed
        driver = threading.Thread(target=self._drive, args=(sessions, ear, speaker), daemon=True)
        if self._stops is not None:
            threading.Thread(target=self._stop_on_signal, daemon=True).start()
        webview.start(driver.start)
        driver.join(timeout=10)  # its clean-up: the chat's background work, the voice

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
        elif name == "pin":  # the window's own business: no page driver is asked
            self.window.on_top = not self.window.on_top
            self._send({"pinned": self.window.on_top})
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
