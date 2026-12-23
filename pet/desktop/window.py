import json
import math
import os
import queue
import signal
import threading
import traceback
import webbrowser
from pathlib import Path

import webview
from webview.errors import JavascriptException
from webview.window import FixPoint

from . import views
from .ear import Ear
from .login import Login
from .menu import Sitting
from .page import Closed, Page
from .settings import App
from .shell import of_system
from ..sessions.factory import Sessions
from ..texts import Common, Menu

WEB = Path(__file__).resolve().parent / "web"
FOLDED = (108, 60)  # the cat alone, with room for its badge and for its ball to roll
LARGEST = (480, 520)
MARGIN = 24


class Desktop:
    """The app's window: a cat that sits on the desktop, with a strip or a small panel beside it where the web page
    draws what the page drivers show; its clicks and keys come back as actions. The drivers run on a thread of their
    own, so the window stays responsive while a model works. The page asks for the size of what it shows; the window
    grows and shrinks from its bottom right corner, where the cat is, so the cat stays put."""

    def __init__(self, installed=None, shell=None):
        self.installed = installed
        self.page = Page(self._send)
        self.window = None
        self.size = FOLDED
        self.corner = None  # the window's bottom right corner on the screen, kept as it moves
        self._demand_lock = threading.Lock()
        self._demand_change = 0
        self._demand = lambda visible, language, speech, home=False: None
        self._lock = threading.Lock()  # the drivers' thread and the window's threads both send
        self._ready = self._shut = False
        self._error = None  # what ended the drivers
        self._waiting = []  # sent before the page could take it
        self._out = queue.SimpleQueue()
        self.shell = (shell or of_system())(self.page, self._send)
        self._stops = self._take_signals()

    def loading(self, on):
        self.page.loading(Common.loading, on)

    def tuning(self, done, total, remaining):
        self.page.tuning(views.tuning(done, total, remaining))

    def run(self, sessions: Sessions, ear, speaker, release, demand):
        self.page.speaker = speaker
        self._demand = demand
        setting = sessions.setting()
        self.shell.begin(setting.load())
        self.corner = self._on_screen(setting.pet_at())
        x, y = self.corner[0] - FOLDED[0], self.corner[1] - FOLDED[1]
        self.window = webview.create_window(Menu.title, url=str(WEB / "index.html"), width=FOLDED[0],
                                            height=FOLDED[1], min_size=FOLDED, x=x, y=y, frameless=True,
                                            transparent=True, on_top=True, easy_drag=False, resizable=False,
                                            hidden=self.shell.hidden)
        self.shell.attach(self.window)
        self.window.expose(self.act)
        self.window.events.closed += self._closed
        self.window.events.moved += self._moved
        driver = threading.Thread(target=self._drive, args=(sessions, ear, speaker), daemon=True)
        if self._stops is not None:
            threading.Thread(target=self._stop_on_signal, daemon=True).start()

        def finish():
            driver.join(timeout=10)  # its clean-up: the chat's background work, the voice
            setting.place_pet(*self.corner)  # once the drivers have ended

        def terminated():
            self._closed()
            try:
                finish()
            finally:
                release()

        def started():
            self.shell.wait_ready()
            driver.start()
            self.shell.settle(terminated)

        threading.Thread(target=self._deliver, daemon=True).start()
        webview.start(started)
        finish()
        if self._error:
            raise self._error

    def _on_screen(self, corner):
        """`corner` when the cat would be seen there, otherwise near the bottom right of the main screen."""
        screens = webview.screens
        if corner and any(s.x + FOLDED[0] <= corner[0] <= s.x + s.width
                          and s.y + FOLDED[1] <= corner[1] <= s.y + s.height for s in screens):
            return corner
        s, (right, bottom) = screens[0], self.shell.room()
        return s.x + s.width - right - MARGIN, s.y + s.height - bottom - MARGIN

    def _moved(self, x, y):
        self.corner = (x + self.size[0], y + self.size[1])

    def _fit(self, size):
        """The page's size for what it shows; near a screen's edge the window moves in to show all of it."""
        *size, ratio = size
        scale = self.shell.scale(ratio)
        w, h = (math.ceil(max(FOLDED[i], min(LARGEST[i], size[i])) * scale) for i in range(2))
        if (w, h) == self.size:
            return
        right, bottom = self.corner
        self.size = (w, h)
        s = next((s for s in webview.screens if s.x < right <= s.x + s.width and s.y < bottom <= s.y + s.height),
                 webview.screens[0])
        inside = max(right - w, s.x), max(bottom - h, s.y)
        moves = inside != (right - w, bottom - h)
        if moves and self.shell.place(*inside, w, h):
            return
        if not self.shell.grow(w, h):
            self.window.resize(w, h, fix_point=FixPoint.SOUTH | FixPoint.EAST)
        if moves:
            self.window.move(*inside)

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
        if name == "demand":
            sequence, visible, language, speech, home = value
            with self._demand_lock:
                if not self._shut and sequence > self._demand_change:
                    self._demand_change = sequence
                    self.shell.card(visible)
                    self._demand(visible, language, speech, home)
                    if not visible:
                        self.page.put("folded")
                    if self.page.speaker:
                        self.page.speaker.prepare(visible, speech)
        elif name == "ready":
            self._loaded()
        elif name == "fit":
            self._fit(value)
        elif name == "drag":
            self.shell.drag(value)
        elif name == "quit":
            self.window.destroy()
        elif name == "hide" and self.shell.can_hide:
            self.shell.hide()
        else:
            self.page.put(name, value)

    def _closed(self):
        with self._lock:
            self._ready, self._shut = False, True
        with self._demand_lock:
            self._demand(False, False, False)
        self.page.put("closed")

    def _drive(self, sessions, ear, speaker):
        app = App(Login(self.installed and self.installed.app), install=self.installed, quit=self.window.destroy,
                  browse=webbrowser.open)
        if self.shell.can_dock:
            app.dock = self.shell.dock
        if self.shell.can_hide:
            app.hide = self.shell.hide
        try:
            Sitting(self.page, sessions, Ear(ear, self.page), speaker, app).run()
        except Closed:
            pass
        except Exception as e:  # told once the window has closed, by whoever runs the app
            self._error = e
        finally:
            if not self._shut:  # the drivers stopped on their own, by an error: the app ends with them
                self.window.destroy()

    def _loaded(self):
        with self._demand_lock:
            if self._demand_change:
                self.page.put("cancel_recording")  # the reloaded page cannot stop the old recording
                self._demand(False, False, False)
                self._demand_change = 0
        with self._lock:
            waiting, self._waiting = self._waiting, []
            self._ready = True
            for message in waiting or [m for m in self.page.replay() if None not in m.values()]:
                self._out.put(message)

    def _send(self, message):
        self.shell.hear(message)
        with self._lock:
            if self._ready:
                self._out.put(message)
            else:
                self._waiting.append(message)

    def _deliver(self):
        """The page answers each message by way of the main thread, so a message sent from there, as when the menu bar
        puts the cat away, would wait for itself for ever: only this thread waits."""
        while True:
            message = self._out.get()
            if self._ready:
                try:
                    self.window.evaluate_js(f"app.receive({json.dumps(message, ensure_ascii=False)})")
                except JavascriptException:  # one message the page could not take: the next ones still go
                    traceback.print_exc()
