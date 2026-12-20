import AppKit
import Foundation
import objc

# The cat of app.js, in its colours; the menu bar draws its outline only, the eyes and nose left open.
CAT = (".X........X.", ".XX......XX.", ".XCX....XCX.", ".XXXXXXXXXX.", ".XEXXXXXXEX.", ".XXXXNNXXXX.",
       ".XCXWWWWXCX.", "..XWWWWWWX..", "..XXXXXXXX..", "..DD.DD.DD..")
PAINT = {"X": "#D97757", "D": "#A8502F", "C": "#F5C4B3", "W": "#F5E6D3", "E": "#2C1A12", "N": "#2C1A12"}
GROUND = "#F7F1EA"
MARK_CELL = 1.5  # points: 18 by 15, the menu bar's size
ICON = 512
DOCK, ACCESSORY = 0, 1  # NSApplicationActivationPolicy
ALL_SPACES = 1 << 0  # NSWindowCollectionBehaviorCanJoinAllSpaces; not FullScreenAuxiliary: kept off full screens


def _colour(hex_):
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, 1.0)


def _cells(paint, cell, left, top):
    for y, row in enumerate(CAT):
        for x, c in enumerate(row):
            if c in paint:
                paint[c].set()
                AppKit.NSRectFill(((left + x * cell, top + y * cell), (cell, cell)))


def _drawn(size, draw):
    """An image drawn again for each screen's resolution, in square pixels."""
    def handler(rect):
        AppKit.NSGraphicsContext.currentContext().setShouldAntialias_(False)
        draw()
        return True
    return AppKit.NSImage.imageWithSize_flipped_drawingHandler_(size, True, handler)


def mark(waiting):
    """The menu bar's cat, black for the system to tint; a dot beside it while the day has something left."""
    black = AppKit.NSColor.blackColor()
    width, height = 12 * MARK_CELL, 10 * MARK_CELL

    def draw():
        _cells({c: black for c in "XDCW"}, MARK_CELL, 0, 0)
        if waiting:
            black.set()
            AppKit.NSBezierPath.bezierPathWithOvalInRect_(((width + 1.5, 0), (4, 4))).fill()

    image = _drawn((width + (6 if waiting else 0), height), draw)
    image.setTemplate_(True)
    return image


def icon():
    """The app's icon: the cat on a light rounded square."""
    cell = ICON * 0.06

    def draw():
        _colour(GROUND).set()
        AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            ((ICON * 0.1, ICON * 0.1), (ICON * 0.8, ICON * 0.8)), ICON * 0.18, ICON * 0.18).fill()
        _cells({c: _colour(v) for c, v in PAINT.items()}, cell, (ICON - 12 * cell) / 2, (ICON - 10 * cell) / 2)

    return _drawn((ICON, ICON), draw)


def settle(window, in_dock):
    """On every desktop, off full screens; in the Dock only when the learner wants it there."""
    window.setCollectionBehavior_(window.collectionBehavior() | ALL_SPACES)
    app = AppKit.NSApplication.sharedApplication()
    app.setApplicationIconImage_(icon())
    show_in_dock(in_dock)


def show_in_dock(on):
    AppKit.NSApplication.sharedApplication().setActivationPolicy_(DOCK if on else ACCESSORY)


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
        self.waiting(False)

    def waiting(self, on):
        self.item.button().setImage_(mark(on))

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
