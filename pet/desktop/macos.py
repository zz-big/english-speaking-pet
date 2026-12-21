from pathlib import Path

import AppKit
import Foundation
import objc
from PyObjCTools import AppHelper

ASSETS = Path(__file__).resolve().parents[2] / "assets"  # drawn by scripts/icon.py
ICON = ASSETS / "icon.icns"
MARK_SIZE = (28, 17)  # points
REST = "menubar"
# What the cat in the menu bar does: its picture, how many points off the ground, and for how many seconds.
WAG = [("menubar-left", 0, .16), (REST, 0, .1), ("menubar-right", 0, .16), (REST, 0, .1)] * 3
CHEER = [("menubar-pleased", 0, .2), ("menubar-pleased", 3, .14), ("menubar-pleased", 0, .2),
         ("menubar-pleased", 3, .14), ("menubar-pleased", 0, 1.2)]
DOCK, ACCESSORY = 0, 1  # NSApplicationActivationPolicy
ALL_SPACES = 1 << 0  # NSWindowCollectionBehaviorCanJoinAllSpaces; not FullScreenAuxiliary: kept off full screens


def mark(waiting, picture=REST, lift=0):
    """The menu bar's cat, black for the system to tint; a dot beside it while the day has something left."""
    width, height = MARK_SIZE
    cat = AppKit.NSImage.alloc().initWithContentsOfFile_(str(ASSETS / f"{picture}.png"))

    def draw(rect):
        if cat:
            cat.drawInRect_(((0, lift), MARK_SIZE))
        if waiting:
            AppKit.NSColor.blackColor().set()
            AppKit.NSBezierPath.bezierPathWithOvalInRect_(((width + 1.5, height - 6), (4, 4))).fill()
        return True

    size = (width + (6 if waiting else 0), height)
    image = AppKit.NSImage.imageWithSize_flipped_drawingHandler_(size, False, draw)
    image.setTemplate_(True)
    return image


def settle(window, in_dock):
    """On every desktop, off full screens; in the Dock only when the learner wants it there."""
    window.setCollectionBehavior_(window.collectionBehavior() | ALL_SPACES)
    app = AppKit.NSApplication.sharedApplication()
    if image := AppKit.NSImage.alloc().initWithContentsOfFile_(str(ICON)):
        app.setApplicationIconImage_(image)
    show_in_dock(in_dock)


def dock_room():
    """How much of the main screen the Dock takes at its right and at its bottom: 0 where it is not, or hides."""
    screen = AppKit.NSScreen.screens()[0]
    whole, free = screen.frame(), screen.visibleFrame()
    return (int(whole.origin.x + whole.size.width - free.origin.x - free.size.width),
            int(free.origin.y - whole.origin.y))


def watch_front(window, tell):
    """Tells True when the window takes the keys, and False when it loses them or another app is clicked: opened
    behind another app the window has no keys to lose."""
    centre = AppKit.NSNotificationCenter.defaultCenter()
    for name, front in ((AppKit.NSWindowDidBecomeKeyNotification, True),
                        (AppKit.NSWindowDidResignKeyNotification, False)):
        centre.addObserverForName_object_queue_usingBlock_(name, window, None, lambda _, front=front: tell(front))
    clicks = AppKit.NSEventMaskLeftMouseDown | AppKit.NSEventMaskRightMouseDown
    AppKit.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(clicks, lambda _: tell(False))


class _Hover(Foundation.NSObject):
    def initWithTell_(self, tell):
        self = objc.super(_Hover, self).init()
        if self is not None:
            self.tell = tell
        return self

    def mouseEntered_(self, event):
        self.tell(True)

    def mouseExited_(self, event):
        self.tell(False)


def watch_mouse(window, tell):
    """Tells True when the mouse comes over the window and False when it leaves; the page only knows while the window
    has the keys. Lasts as long as what it returns is kept."""
    view = window.contentView().superview()  # the toolkit puts in another content view once the page has loaded
    options = AppKit.NSTrackingMouseEnteredAndExited | AppKit.NSTrackingActiveAlways | AppKit.NSTrackingInVisibleRect
    hover = _Hover.alloc().initWithTell_(tell)
    view.addTrackingArea_(AppKit.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
        view.bounds(), options, hover, None))
    return hover


def when_opened_again(call):
    """A click on its picture in the Dock, or opening the app while it runs."""
    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        call()
        return True

    objc.classAddMethods(type(AppKit.NSApplication.sharedApplication().delegate()), [
        objc.selector(applicationShouldHandleReopen_hasVisibleWindows_,
                      selector=b"applicationShouldHandleReopen:hasVisibleWindows:", signature=b"Z@:@Z")])
    # The application looks up what its delegate can do when it is set.
    app = AppKit.NSApplication.sharedApplication()
    app.setDelegate_(app.delegate())


def show_in_dock(on):
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(DOCK if on else ACCESSORY)


def before_terminating(finish):
    """Cmd+Q, the Dock's Quit and logging out end the process at once: nothing after the toolkit's loop runs, and the
    model servers would outlive the app. Called on the main thread."""
    AppKit.NSNotificationCenter.defaultCenter().addObserverForName_object_queue_usingBlock_(
        AppKit.NSApplicationWillTerminateNotification, None, None, lambda _: finish())


class _Target(Foundation.NSObject, protocols=[objc.protocolNamed("NSMenuDelegate")]):
    def initWithBar_(self, bar):
        self = objc.super(_Target, self).init()
        if self is not None:
            self.bar = bar
        return self

    def pick_(self, item):
        self.bar.picked(item.representedObject())

    def menuNeedsUpdate_(self, menu):
        self.bar.fill(menu)


class MenuBar:
    """The cat in the menu bar. Its menu is made each time it opens from `rows()`: (title, key, checked, enabled,
    shortcut), a row of None for a line, or (title, rows) for a submenu; a pick calls `pick(key)`. Runs on the main
    thread."""

    def __init__(self, rows, pick):
        self.rows, self.pick = rows, pick
        self.target = _Target.alloc().initWithBar_(self)
        self.item = AppKit.NSStatusBar.systemStatusBar().statusItemWithLength_(AppKit.NSVariableStatusItemLength)
        menu = AppKit.NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        menu.setDelegate_(self.target)
        self.item.setMenu_(menu)
        self.left, self.moves = False, []
        self.waiting(False)

    def seen(self):
        """False when a full menu bar leaves it out or puts it behind the camera."""
        return bool(self.item.button().window().occlusionState() & AppKit.NSWindowOcclusionStateVisible)

    def waiting(self, on):
        self.left = on
        if not self.moves:
            self.item.button().setImage_(mark(on))

    def play(self, moves):
        """One of WAG and CHEER, then still again. It moves only when there is something to say."""
        if self.moves or AppKit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion():
            return
        self.moves = list(moves)
        self._step()

    def _step(self):
        if not self.moves:
            self.waiting(self.left)
            return
        picture, lift, seconds = self.moves[0]
        self.item.button().setImage_(mark(self.left, picture, lift))
        AppHelper.callLater(seconds, self._next)

    def _next(self):
        self.moves.pop(0)
        self._step()

    def picked(self, key):
        self.pick(key)

    def fill(self, menu):
        menu.removeAllItems()
        for row in self.rows():
            menu.addItem_(self._item(row))

    def _item(self, row):
        if row is None:
            return AppKit.NSMenuItem.separatorItem()
        if len(row) == 2:
            title, rows = row
            item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
            sub = AppKit.NSMenu.alloc().init()
            sub.setAutoenablesItems_(False)
            for r in rows:
                sub.addItem_(self._item(r))
            item.setSubmenu_(sub)
            return item
        title, key, checked, enabled, shortcut = row
        item = AppKit.NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, "pick:", shortcut)
        item.setTarget_(self.target)
        item.setRepresentedObject_(key)
        item.setState_(AppKit.NSControlStateValueOn if checked else AppKit.NSControlStateValueOff)
        item.setEnabled_(enabled)
        return item
