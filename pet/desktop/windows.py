import ctypes
from ctypes.wintypes import POINT

from ..texts import App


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


def dragged_to(form, grip):
    """Where the window belongs for the mouse to stay on the point it was taken by, in the screen's pixels."""
    mouse = POINT()
    if not ctypes.windll.user32.GetCursorPos(ctypes.byref(mouse)):
        return None
    return round((mouse.x - grip[0]) / form._scale), round((mouse.y - grip[1]) / form._scale)
