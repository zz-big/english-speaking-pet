import ctypes
import time
from ctypes.wintypes import POINT

from ..texts import App, Menu, Tray, in_chinese

FRAME = 1 / 120  # seconds
KEEP_ORDER, KEEP_FOCUS = 0x0004, 0x0010  # SWP_NOZORDER, SWP_NOACTIVATE
LEFT, RIGHT, SWAPPED = 0x01, 0x02, 23  # VK_LBUTTON, VK_RBUTTON, SM_SWAPBUTTON


def require_webview(renderer):
    """Without WebView2 the toolkit falls back to Internet Explorer's engine, which cannot run the page."""
    if renderer != "edgechromium":
        raise SystemExit(App.webview_missing)


def tray_icon(path):
    from Microsoft.Win32 import Registry
    from System.Drawing import Bitmap, Color, Icon, SystemIcons

    if not path.is_file():
        return SystemIcons.Application.Clone()
    key = r"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    bitmap = Bitmap(str(path))
    try:
        if not Registry.GetValue(key, "SystemUsesLightTheme", 1):
            for x in range(bitmap.Width):
                for y in range(bitmap.Height):
                    bitmap.SetPixel(x, y, Color.FromArgb(bitmap.GetPixel(x, y).A, Color.White))
        handle = bitmap.GetHicon()
        try:
            return Icon.FromHandle(handle).Clone()
        finally:
            ctypes.windll.user32.DestroyIcon(ctypes.c_void_p(handle.ToInt64()))
    finally:
        bitmap.Dispose()


class Notification:
    def __init__(self, form, icon_path, page, send):
        from System.Windows.Forms import ContextMenuStrip, NotifyIcon, ToolStripMenuItem

        self.form, self.page, self.send = form, page, send
        self.menu = ContextMenuStrip()
        self.toggle = ToolStripMenuItem()
        self.toggle.Click += self._toggle
        quit_item = ToolStripMenuItem(Menu.quit)
        quit_item.Click += self._quit
        self.menu.Items.Add(self.toggle)
        self.menu.Items.Add(quit_item)
        self.menu.Opening += self._label
        self.icon = tray_icon(icon_path)
        self.bar = NotifyIcon()
        self.bar.Icon = self.icon
        self.bar.Text = Menu.title
        self.bar.ContextMenuStrip = self.menu
        self.bar.MouseClick += self._click
        form.FormClosed += self._dispose
        self.bar.Visible = True
        # ShowInTaskbar recreates the handle while WebView2 is attaching to it.
        handle = ctypes.c_void_p(form.Handle.ToInt64())
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(handle, -20)
        user32.SetWindowLongW(handle, -20, (style & ~0x40000) | 0x80)  # WS_EX_APPWINDOW, WS_EX_TOOLWINDOW

    def _label(self, *_):
        name = (self.page.framed or {}).get("name", Menu.title)
        self.toggle.Text = in_chinese(Tray.hide if self.form.Visible else Tray.show, name).replace("&", "&&")

    def _click(self, sender, event):
        from System.Windows.Forms import MouseButtons
        if event.Button == MouseButtons.Left:
            self._toggle()

    def _toggle(self, *_):
        if self.form.Visible:
            self.hide()
        else:
            self.send({"quiet": False, "putAway": False})
            self.form.Show()
            self.form.Activate()

    def hide(self):
        from System import Action
        if self.form.InvokeRequired:
            self.form.BeginInvoke(Action(self.hide))
        elif self.form.Visible:
            self.send({"quiet": True, "putAway": True})
            self.form.Hide()

    def _quit(self, *_):
        self.form.Close()

    def _dispose(self, *_):
        self.bar.Visible = False
        self.bar.Dispose()
        self.menu.Dispose()
        self.icon.Dispose()


def make_transparent(form):
    """The frame drawn by the system, extended over the whole window, is see-through where it is black and, unlike a
    transparency key, takes clicks."""
    from System.Drawing import Color
    from System.Windows.Forms import DockStyle
    form.BackColor = Color.Black
    margins = (ctypes.c_int * 4)(-1, -1, -1, -1)
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(ctypes.c_void_p(form.Handle.ToInt64()), ctypes.byref(margins))

    # WebView2 can paint a native caption over transparent content (WebView2Feedback #5492).
    # Keep that strip outside the parent's clip. The page measures everything from the bottom right.
    browser = form.webview
    browser.Dock = getattr(DockStyle, "None")

    def fit(*_):
        inset = round(48 * form._scale)
        browser.SetBounds(0, -inset, form.ClientSize.Width, form.ClientSize.Height + inset)

    form.ClientSizeChanged += fit
    fit()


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
    grip_y = grip[1] + form.webview.Top
    while held():
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(mouse)) and (mouse.x, mouse.y) != last:
            last = mouse.x, mouse.y
            move(round((mouse.x - grip[0]) / form._scale), round((mouse.y - grip_y) / form._scale))
        time.sleep(FRAME)
