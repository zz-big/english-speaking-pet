import ctypes
import time
from ctypes.wintypes import POINT

from ..texts import App

FRAME = 1 / 120  # seconds
KEEP_ORDER, KEEP_FOCUS = 0x0004, 0x0010  # SWP_NOZORDER, SWP_NOACTIVATE
LEFT, RIGHT, SWAPPED = 0x01, 0x02, 23  # VK_LBUTTON, VK_RBUTTON, SM_SWAPBUTTON


def require_webview(renderer):
    """Without WebView2 the toolkit falls back to Internet Explorer's engine, which cannot run the page."""
    if renderer != "edgechromium":
        raise SystemExit(App.webview_missing)


def make_transparent(form):
    """The frame drawn by the system, extended over the whole window, is see-through where it is black and, unlike a
    transparency key, takes clicks."""
    from System.Drawing import Color
    form.BackColor = Color.Black
    margins = (ctypes.c_int * 4)(-1, -1, -1, -1)
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(ctypes.c_void_p(form.Handle.ToInt64()), ctypes.byref(margins))


def enlarged(form, ratio):
    """How much larger the page is than the toolkit takes it to be: a page pixel is `ratio` of the screen's, with the
    system's text size in it, while the toolkit goes by the monitor alone."""
    return ratio / form._scale


def place(form, x, y, width, height):
    """Moved and sized in one step, where the toolkit's two would show the window in between."""
    bounds = (int(n * form._scale) for n in (x, y, width, height))
    ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(form.Handle.ToInt64()), None, *bounds, KEEP_ORDER | KEEP_FOCUS)


def held():
    """Whether the main mouse button is down, the right one where the two are swapped."""
    user32 = ctypes.windll.user32
    return bool(user32.GetAsyncKeyState(RIGHT if user32.GetSystemMetrics(SWAPPED) else LEFT) & 0x8000)


def drag(form, grip, move):
    """Moves the window with the mouse, by the point it was taken by in the screen's pixels, until the button is let
    go. The page only starts it: telling of every step would take a thread and an answer each."""
    mouse, last = POINT(), None
    while held():
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(mouse)) and (mouse.x, mouse.y) != last:
            last = mouse.x, mouse.y
            move(round((mouse.x - grip[0]) / form._scale), round((mouse.y - grip[1]) / form._scale))
        time.sleep(FRAME)
