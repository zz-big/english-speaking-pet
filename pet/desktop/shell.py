import sys


class Shell:
    """What a system adds around the window: where it stands clear of the taskbar, how it is sized and dragged, and
    where the cat goes when put away. This one adds nothing."""
    can_hide = can_dock = False
    hidden = False  # put away when the app last closed

    def __init__(self, page, send):
        self.page, self.send = page, send
        self.window = None

    def begin(self, chosen):
        """Before the window is made; `chosen` are the settings."""

    def attach(self, window):
        """Once it is made, before it shows."""
        self.window = window

    def wait_ready(self):
        """Until what the page drivers ask of the shell is there."""

    def settle(self, terminated):
        """Once the toolkit's loop runs. `terminated` cleans up when the system ends the app."""

    def hear(self, message):
        """What the page is told; from any thread."""

    def room(self):
        """How much of the main screen is taken at its right and at its bottom."""
        return 0, 0

    def scale(self, ratio):
        """How much larger the page is than the toolkit takes it to be; `ratio` is the page's own."""
        return 1

    def place(self, x, y, width, height):
        """Moves and sizes the window in one step; False where the toolkit's two steps will do."""
        return False

    def grow(self, width, height):
        """Sizes the window from its bottom right corner; False where the toolkit's way will do."""
        return False

    def drag(self, grip):
        """Has the window follow the mouse, where the page asks for it."""

    def card(self, visible):
        """Whether the card is open, independently of the pet itself."""

    def hide(self):
        """Puts the cat away."""

    def dock(self, on): ...


def of_system():
    if sys.platform == "darwin":
        from .macos_shell import MacShell
        return MacShell
    if sys.platform == "win32":
        from .windows import WindowsShell
        return WindowsShell
    return Shell
