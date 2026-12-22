import json
import math
import os
import queue
import signal
import sys
import threading
import webbrowser
from pathlib import Path

import webview
from webview.window import FixPoint

from .ear import Ear
from .login import Login
from .menu import Sitting
from .page import Closed, Page
from .settings import App
from ..sessions.factory import Sessions
from ..texts import Common, Menu

WEB = Path(__file__).resolve().parent / "web"
FOLDED = (108, 60)  # the cat alone, with room for its badge and for its ball to roll
LARGEST = (480, 520)
MARGIN = 24
WINDOWS = sys.platform == "win32"
TASKBAR = 48  # high on Windows, where it is not asked for


class Desktop:
    """The app's window: a cat that sits on the desktop, with a strip or a small panel beside it where the web page
    draws what the page drivers show; its clicks and keys come back as actions. The drivers run on a thread of their
    own, so the window stays responsive while a model works. The page asks for the size of what it shows; the window
    grows and shrinks from its bottom right corner, where the cat is, so the cat stays put."""

    def __init__(self, installed=None):
        self.installed = installed
        self.page = Page(self._send)
        self.window = None
        self.size = FOLDED
        self.corner = None  # the window's bottom right corner on the screen, kept as it moves
        self._demand_lock = threading.Lock()
        self._demand_change = 0
        self._demand = lambda visible, language, speech: None
        self._lock = threading.Lock()  # the drivers' thread and the window's threads both send
        self._ready = self._shut = False
        self._waiting = []  # sent before the page could take it
        self._out = queue.SimpleQueue()
        self.notification = None
        self.tray = None  # macOS: the menu bar's cat, and what is done from there
        self._mouse = None
        self._stops = self._take_signals()

    def loading(self, on):
        self.page.loading(Common.loading, on)

    def run(self, sessions: Sessions, ear, speaker, release, demand):
        self.page.speaker = speaker
        self._demand = demand
        setting = sessions.setting()
        if sys.platform == "darwin":
            from .tray import Tray
            _take_first_click()
            chosen = setting.load()
            self.tray = Tray(self.page, self._send, chosen.pet_hidden, chosen.in_dock)
        self.corner = self._on_screen(setting.pet_at())
        x, y = self.corner[0] - FOLDED[0], self.corner[1] - FOLDED[1]
        if WINDOWS:
            webview.settings["DRAG_REGION_SELECTOR"] = ".dragged-by-app"  # none: see `drag` in app.js
        self.window = webview.create_window(Menu.title, url=str(WEB / "index.html"), width=FOLDED[0],
                                            height=FOLDED[1], min_size=FOLDED, x=x, y=y, frameless=True,
                                            transparent=True, on_top=True, easy_drag=False, resizable=False,
                                            hidden=bool(self.tray and self.tray.hidden))
        if WINDOWS:
            from . import windows
            self.window.events.initialized += windows.require_webview
            self.window.events.before_show += self._windows_shell
        self.window.expose(self.act)
        self.window.events.closed += self._closed
        self.window.events.moved += self._moved
        driver = threading.Thread(target=self._drive, args=(sessions, ear, speaker), daemon=True)
        if self._stops is not None:
            threading.Thread(target=self._stop_on_signal, daemon=True).start()

        def finish():
            driver.join(timeout=10)  # its clean-up: the chat's background work, the voice
            setting.place_pet(*self.corner)  # here, on the thread the database was opened on

        def terminated():
            self._closed()
            try:
                finish()
            finally:
                release()

        self._terminated = terminated
        threading.Thread(target=self._deliver, daemon=True).start()
        webview.start(self._started, (driver,))
        finish()

    def _windows_shell(self):
        from . import windows
        form = self.window.native
        try:
            icon = WEB.parents[2] / "assets" / "menubar.png"
            self.notification = windows.Notification(form, icon, self.page, self._send)
        finally:
            windows.make_transparent(form)

    def _started(self, driver):
        if WINDOWS:
            self.window.events.before_show.wait(10)
        driver.start()
        if self.tray:
            self.tray.on_main(self._dress)

    def _dress(self):
        from . import macos
        self.tray.start(self.window)
        macos.before_terminating(self._terminated)
        macos.watch_front(self.window.native, lambda front: self._send({"front": front}))
        self._mouse = macos.watch_mouse(self.window.native, lambda over: self._send({"over": over}))

    @staticmethod
    def _on_screen(corner):
        """`corner` when the cat would be seen there, otherwise near the bottom right of the main screen."""
        screens = webview.screens
        if corner and any(s.x + FOLDED[0] <= corner[0] <= s.x + s.width
                          and s.y + FOLDED[1] <= corner[1] <= s.y + s.height for s in screens):
            return corner
        s, right, bottom = screens[0], 0, TASKBAR
        if sys.platform == "darwin":
            from . import macos
            right, bottom = macos.dock_room()
        return s.x + s.width - right - MARGIN, s.y + s.height - bottom - MARGIN

    def _moved(self, x, y):
        self.corner = (x + self.size[0], y + self.size[1])

    def _drag(self, grip):
        from . import windows
        windows.drag(self.window.native, grip, self.window.move)

    def _fit(self, size):
        """The page's size for what it shows; near a screen's edge the window moves in to show all of it."""
        *size, ratio = size
        scale = 1
        if WINDOWS:
            from . import windows
            scale = windows.enlarged(self.window.native, ratio)
        w, h = (math.ceil(max(FOLDED[i], min(LARGEST[i], size[i])) * scale) for i in range(2))
        if (w, h) == self.size:
            return
        right, bottom = self.corner
        self.size = (w, h)
        s = next((s for s in webview.screens if s.x < right <= s.x + s.width and s.y < bottom <= s.y + s.height),
                 webview.screens[0])
        inside = max(right - w, s.x), max(bottom - h, s.y)
        moves = inside != (right - w, bottom - h)
        if moves and WINDOWS:
            windows.place(self.window.native, *inside, w, h)
            return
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
            sequence, visible, language, speech = value
            with self._demand_lock:
                if not self._shut and sequence > self._demand_change:
                    self._demand_change = sequence
                    self._demand(visible, language, speech)
                    if self.page.speaker:
                        self.page.speaker.prepare(visible, speech)
        elif name == "ready":
            self._loaded()
        elif name == "fit":
            self._fit(value)
        elif name == "drag":
            self._drag(value)
        elif name == "quit":
            self.window.destroy()
        elif name == "hide" and self.notification:
            self.notification.hide()
        elif name == "hide" and self.tray:
            self.tray.on_main(self.tray.hide, True)
        else:
            self.page.put(name, value)

    def _closed(self):
        with self._lock:
            self._ready, self._shut = False, True
        with self._demand_lock:
            self._demand(False, False, False)
        self.page.put("closed")

    def _drive(self, sessions, ear, speaker):
        tray = self.tray
        app = App(Login(self.installed and self.installed.app), install=self.installed, quit=self.window.destroy,
                  browse=webbrowser.open)
        if tray:
            app.dock = lambda on: tray.on_main(tray.dock, on)
            app.hide = lambda: tray.on_main(tray.hide, True)
        elif self.notification:
            app.hide = self.notification.hide
        try:
            Sitting(self.page, sessions, Ear(ear, self.page), speaker, app.hide is not None, app).run()
        except Closed:
            pass
        finally:
            if not self._shut:  # the drivers stopped on their own, by an error: the app ends with them
                self.window.destroy()

    def _loaded(self):
        with self._demand_lock:
            if self._demand_change:
                self._demand(False, False, False)
                self._demand_change = 0
        with self._lock:
            waiting, self._waiting = self._waiting, []
            self._ready = True
            for message in waiting or [m for m in self.page.replay() if None not in m.values()]:
                self._out.put(message)

    def _send(self, message):
        if self.tray:
            self.tray.hear(message)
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
                self.window.evaluate_js(f"app.receive({json.dumps(message, ensure_ascii=False)})")


def _take_first_click():
    # On macOS a click on a window that is not in front only brings it forward, so the cat would need two clicks.
    import objc
    from webview.platforms.cocoa import BrowserView

    def acceptsFirstMouse_(self, event):
        return True

    objc.classAddMethods(BrowserView.WebKitHost, [
        objc.selector(acceptsFirstMouse_, selector=b"acceptsFirstMouse:", signature=b"Z@:@")])
