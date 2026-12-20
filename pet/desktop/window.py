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
from ..sessions.settings import REMINDERS
from ..texts import Common, Menu, Settings, Tray

WEB = Path(__file__).resolve().parent / "web"
FOLDED = (64, 52)  # the cat alone, with room for its badge
LARGEST = (480, 520)
MARGIN = 24
PAUSE = 3600  # seconds the cat keeps quiet when asked to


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
        self.bar = self._on_main = None  # macOS: the menu bar's cat, and how to reach the main thread
        self.hidden = self.in_dock = self.paused = False
        self._unpause = None
        self._stops = self._take_signals()

    def loading(self):
        self.page.note(Common.loading)

    def run(self, sessions: Sessions, ear, speaker):
        mac = sys.platform == "darwin"
        if mac:
            _take_first_click()
        setting = sessions.setting()
        chosen = setting.load()
        self.hidden, self.in_dock = mac and chosen.pet_hidden, chosen.in_dock
        self.corner = self._on_screen(setting.pet_at())
        x, y = self.corner[0] - FOLDED[0], self.corner[1] - FOLDED[1]
        self.window = webview.create_window(Menu.title, url=str(WEB / "index.html"), width=FOLDED[0],
                                            height=FOLDED[1], x=x, y=y, frameless=True, transparent=True,
                                            on_top=True, easy_drag=False, resizable=False, hidden=self.hidden)
        self.window.expose(self.act)
        self.window.events.closed += self._closed
        self.window.events.moved += self._moved
        driver = threading.Thread(target=self._drive, args=(sessions, ear, speaker, mac), daemon=True)
        if self._stops is not None:
            threading.Thread(target=self._stop_on_signal, daemon=True).start()
        webview.start(self._started, (driver, mac))
        driver.join(timeout=10)  # its clean-up: the chat's background work, the voice
        setting.place_pet(*self.corner)  # here, on the thread the database was opened on

    def _started(self, driver, mac):
        driver.start()
        self._quiet()
        if mac:
            from PyObjCTools import AppHelper
            self._on_main = AppHelper.callAfter
            self._on_main(self._dress)

    def _dress(self):
        from . import macos
        macos.settle(self.window.native, self.in_dock)
        self.bar = macos.MenuBar(self._tray_rows, self._tray_pick)
        self._mark(self.page.pet_state)

    def _mark(self, pet):
        if self.bar:
            self.bar.waiting(bool(pet and pet["left"]))

    # The menu bar's menu, made each time it opens; its picks come in on the main thread.

    def _tray_rows(self):
        pet, framed = self.page.pet_state or {}, self.page.framed or {}
        minutes = framed.get("remind", {}).get("minutes", 0)
        settled = bool(framed.get("back"))  # not during the first run, which has to be gone through first
        remind = [(Settings.reminds[m], f"remind:{m}", m == minutes, True, "") for m in REMINDERS]
        if minutes not in REMINDERS:
            remind.append((Tray.minutes.format(n=minutes), f"remind:{minutes}", True, True, ""))
        left = pet.get("left", 0)
        return [(Tray.left.format(n=left) if left else Tray.done, "", False, False, ""),
                (Tray.show if self.hidden else Tray.hide, "hide", False, True, "h"),
                (Tray.today, "go:today", False, settled and not pet.get("done", False), ""),
                None,
                *((getattr(Menu, p), f"go:{p}", False, settled, "") for p in ("articles", "stats", "settings")),
                (Settings.remind, remind),
                (Tray.paused if self.paused else Tray.pause, "pause", False, True, ""),
                (Tray.dock, "dock", self.in_dock, True, ""),
                None,
                (Menu.quit, "quit", False, True, "q")]

    def _tray_pick(self, key):
        name, _, value = key.partition(":")
        if name == "hide":
            self.hide(not self.hidden)
        elif name == "go":
            self.hide(False)
            self.page.open()
            self.page.put("go", value)
        elif name == "remind":
            self.page.put("remind", int(value))
        elif name == "pause":
            self.pause(not self.paused)
        elif name == "dock":
            from . import macos
            self.in_dock = not self.in_dock
            macos.show_in_dock(self.in_dock)
            self.page.put("in_dock", self.in_dock)
        elif name == "quit":
            self.window.destroy()

    def hide(self, hidden):
        """Put away in the menu bar, or out again; quiet while away."""
        if hidden == self.hidden or self.bar is None:
            return
        self.hidden = hidden
        (self.window.hide if hidden else self.window.show)()
        self.page.put("pet_hidden", hidden)
        self._quiet()

    def pause(self, on):
        self.paused = on
        if self._unpause:
            self._unpause.cancel()
        if on:
            self._unpause = threading.Timer(PAUSE, self.pause, (False,))
            self._unpause.daemon = True
            self._unpause.start()
        self._quiet()

    def _quiet(self):
        self._send({"quiet": self.hidden or self.paused})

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
        elif name == "hide":
            self._on_main(self.hide, True)
        else:
            self.page.put(name, value)

    def _closed(self):
        with self._lock:
            self._ready, self._shut = False, True
        self.page.put("closed")

    def _drive(self, sessions, ear, speaker, can_hide):
        try:
            Sitting(self.page, sessions, Ear(ear, self.page), speaker, can_hide).run()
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
        if "pet" in message and self._on_main:
            self._on_main(self._mark, message["pet"])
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
