import threading

from . import macos
from .page import Page
from ..sessions.settings import REMINDERS
from ..texts import Menu, Settings, in_chinese
from ..texts import Tray as T

SETTLED = 1.5  # seconds until the menu bar has found its picture a place
PAUSE = 3600  # seconds the cat keeps quiet when asked to


class Tray:
    """macOS: the cat in the menu bar and its menu, and what is done from there: putting the desktop's cat away,
    keeping it quiet, showing the app in the Dock. Its methods run on the main thread, which `on_main` reaches from
    the others; only `hear` and `on_main` may be called from any."""

    def __init__(self, page: Page, send, hidden, in_dock):
        self.page, self.send = page, send
        self.hidden, self.in_dock, self.paused = hidden, in_dock, False
        self.window = self.bar = None
        self._unpause = self._beckon = None
        self._day_done = None  # not known yet

    @staticmethod
    def on_main(call, *args):
        macos.AppHelper.callAfter(call, *args)

    def start(self, window):
        """Once the window is there."""
        self.window = window
        macos.settle(window.native, self.in_dock)
        self.bar = macos.MenuBar(self._rows, self._pick)
        macos.when_opened_again(lambda: self.hide(False))
        if self.hidden:
            macos.AppHelper.callLater(SETTLED, self._come_out_if_lost)
        self._mark(self.page.pet_state)
        self._quiet()

    def hear(self, message):
        """What the page is told, in as far as the menu bar shows it."""
        if "pet" in message:
            self.on_main(self._mark, message["pet"])
        if "frame" in message:  # how often it asks may have changed
            self.on_main(self._time_beckoning)

    def dock(self, on):
        self.in_dock = on
        macos.show_in_dock(on)

    def hide(self, hidden):
        """Put away in the menu bar, or out again; quiet while away. Where the menu bar has no room to show it, it is
        in the Dock while away, to be called back from there."""
        if hidden == self.hidden or self.bar is None:
            return
        self.hidden = hidden
        if not self.in_dock:
            macos.show_in_dock(hidden and not self.bar.seen())
        self.send({"over": False})  # taken from under the mouse, it is not told that the mouse left
        (self.window.hide if hidden else self.window.show)()
        self.page.put("pet_hidden", hidden)
        self._quiet()

    def pause(self, on):
        self.paused = on
        if self._unpause:
            self._unpause.cancel()
        if on:
            self._unpause = threading.Timer(PAUSE, self.on_main, (self.pause, False))
            self._unpause.daemon = True
            self._unpause.start()
        self._quiet()

    def _quiet(self):
        self.send({"quiet": self.hidden or self.paused, "putAway": self.hidden})
        self._time_beckoning()

    def _come_out_if_lost(self):
        """Put away the last time, with no picture in the menu bar to call it back by."""
        if self.hidden and not self.bar.seen():
            self.hide(False)

    def _mark(self, pet):
        if not self.bar or not pet:
            return
        if pet["done"] and self._day_done is False:
            self.bar.play(macos.CHEER)
        self._day_done = pet["done"]

    def _time_beckoning(self):
        """Put away, the cat asks nothing; when a question would be due, the one in the menu bar wags its tail."""
        if self._beckon:
            self._beckon.cancel()
        minutes = (self.page.framed or {}).get("remind", {}).get("minutes", 0)
        self._beckon = None
        if self.hidden and not self.paused and minutes:
            self._beckon = threading.Timer(minutes * 60, self.on_main, (self._wag,))
            self._beckon.daemon = True
            self._beckon.start()

    def _wag(self):
        pet = self.page.pet_state
        if self.hidden and not self.paused and pet and not pet["done"]:
            self.bar.play(macos.WAG)
        self._time_beckoning()

    # The menu bar's menu, made each time it opens; its picks come in on the main thread.

    def _rows(self):
        pet, framed = self.page.pet_state or {}, self.page.framed or {}
        minutes = framed.get("remind", {}).get("minutes", 0)
        settled = bool(framed.get("back"))  # not during the first run, which has to be gone through first
        remind = [(Settings.reminds[m], f"remind:{m}", m == minutes, True, "") for m in REMINDERS]
        if minutes not in REMINDERS:
            remind.append((T.minutes.format(n=minutes), f"remind:{minutes}", True, True, ""))
        left = pet.get("left", 0)
        rest = T.done if pet.get("done", True) else pet["say"]
        return [(T.left.format(n=left) if left else rest, "", False, False, ""),
                (in_chinese(T.show if self.hidden else T.hide, framed.get("name", "")),
                 "hide", False, True, "h"),
                (T.today, "go:today", False, settled and not pet.get("done", False), ""),
                None,
                *((getattr(Menu, p), f"go:{p}", False, settled, "") for p in ("articles", "stats", "settings")),
                (Settings.remind, remind),
                (T.paused if self.paused else T.pause, "pause", False, True, ""),
                (Settings.dock, "dock", self.in_dock, True, ""),
                None,
                (Menu.quit, "quit", False, True, "q")]

    def _pick(self, key):
        name, _, value = key.partition(":")
        if name == "hide":
            self.hide(not self.hidden)
        elif name == "go":
            self.hide(False)
            self.window.show()  # in front, so that a click elsewhere folds it
            self.page.open()
            self.page.put("go", value)
        elif name == "remind":
            self.page.put("remind", int(value))
        elif name == "pause":
            self.pause(not self.paused)
        elif name == "dock":
            self.dock(not self.in_dock)
            self.page.put("in_dock", self.in_dock)
        elif name == "quit":
            self.window.destroy()
