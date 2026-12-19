"""Terminal input and output: single keys, one card per screen, and lines of conversation."""
import atexit
import os
import re
import select
import shutil
import sys
import termios
import tty

from ..core.text import printable
from ..texts import Common, Input
from .view import Screen, width

TTY = sys.stdin.isatty() and sys.stdout.isatty()


def _style(*codes):
    """A function that wraps text in terminal styles; plain text when output is not a terminal."""
    start = "".join(f"\033[{c}m" for c in codes)
    return lambda text: f"{start}{text}\033[0m" if TTY else str(text)


# The only place colours are defined; everything else calls these.
bold, dim, green, red, blue = _style(1), _style(2), _style(32), _style(31), _style(34)
focus = _style(1, 34)  # the part to look at: a gap, a first letter
typed = _style(1, 32)  # what the learner has typed correctly so far
_pending = []
_saved = None  # terminal settings to restore
INDENT = "  "  # every screen line starts here; callers never write it themselves
NAMES = {"\r": "enter", "\n": "enter", " ": "enter", "\x7f": "back", "\b": "back", "\x1b": "esc", "\t": "tab"}
ESCAPES = re.compile(r"\033(?:\[[0-9;?]*[A-Za-z]|[78])")
# Where the cursor is, in terminal rows written since the program started, so that a line left empty by
# reserve() can be filled in later. Everything written goes through _out(), which keeps the count.
_row = _col = 0
_frames = 0  # a new frame clears the screen, and with it every reserved line


def _advance(text):
    """Move the counted cursor over text as the terminal would, wrapping at its width."""
    global _row, _col
    columns = shutil.get_terminal_size().columns
    for c in ESCAPES.sub("", text):
        if c == "\n":
            _row, _col = _row + 1, 0
        elif c == "\r":
            _col = 0
        else:
            w = width(c)
            if _col + w > columns:
                _row, _col = _row + 1, 0
            _col += w


def _out(text="", end="\n"):
    print(text, end=end, flush=True)
    if TTY:
        _advance(f"{text}{end}")


def _key_mode():
    """Keys arrive at once and unechoed. Stays on between keys, so typing ahead is neither lost nor printed."""
    global _saved
    if _saved is None:
        fd = sys.stdin.fileno()
        _saved = termios.tcgetattr(fd)
        tty.setcbreak(fd, termios.TCSADRAIN)  # Ctrl+C still works


def _line_mode():
    global _saved
    if _saved is not None:
        termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, _saved)
        _saved = None


atexit.register(_line_mode)


def indent(text):
    """Put each non-empty line at the screen margin."""
    return "\n".join(INDENT + line if line else line for line in str(text).split("\n"))


def show(*lines):
    """Print lines at the screen margin; a line may hold several, and an empty one is a gap."""
    _out(indent("\n".join(map(str, lines))))


def key(prompt="", timeout=None, echo=True, margin=True):
    """Wait for one key. Return 'enter', 'back', 'esc', 'tab', or the lower-case character.

    Space counts as enter.
    With a timeout, return None when nothing was pressed.
    echo=False leaves the cursor alone, for screens that redraw in place.
    The prompt is put at the screen margin, with a space after it; margin=False leaves it as given.
    """
    if prompt:
        _out(f"{indent(prompt)} " if margin else prompt, end="")
    if not TTY:
        typed = input()
        return typed.strip().lower()[:1] or "enter"
    _key_mode()
    fd = sys.stdin.fileno()
    while True:
        if not _pending:
            if timeout is not None and not select.select([fd], [], [], timeout)[0]:
                return None
            data = os.read(fd, 64)
            if not data:
                raise EOFError
            if data.startswith(b"\x1b") and data != b"\x1b":
                continue  # arrow and function keys are ignored
            _pending.extend(data.decode(errors="ignore"))
        while _pending:
            c = _pending.pop(0)
            if c == "\x04":
                raise EOFError
            if not c.isascii():
                _pending.clear()
                _out("\n" + indent(dim(Input.switch_ime)) + " ", end="")
                break
            if echo:
                _out()
            return NAMES.get(c, c.lower())


def line(prompt="", margin=True):
    """Read typed text after a prompt at the screen margin (margin=False: the prompt as given)."""
    _pending.clear()
    _line_mode()
    prompt = indent(prompt) if margin else prompt
    text = input(prompt)
    if TTY:
        _advance(f"{prompt}{text}\n")  # the terminal echoed what was typed
    return printable(text).strip()


def text(prompt=""):
    """Read pasted text of any length and any number of lines, ended by Ctrl+D; None when Esc comes first.
    Keys are read raw: a terminal's line editing would cut long lines short."""
    show(prompt)
    if not TTY:
        return sys.stdin.read()
    _pending.clear()
    _key_mode()
    fd, data = sys.stdin.fileno(), bytearray()
    while chunk := os.read(fd, 65536):
        if not data and chunk == b"\x1b":
            return None
        if b"\x04" in chunk:
            data += chunk[:chunk.index(b"\x04")]
            break
        data += chunk
    return data.decode(errors="ignore")


def size():
    """(columns, rows) of the terminal."""
    columns, rows = shutil.get_terminal_size()
    return columns, rows


def bar(title, done=0, total=0):
    dots = f"  {blue('━' * done)}{dim('━' * (total - done) + f'  {done}/{total}')}" if total else ""
    return f"\n{bold(title)}{dots}\n"


def draw(screen: Screen):
    """Draw a screen: its title bar, its lines, and its keys after a gap."""
    hints = ("", keys(**screen.keys)) if screen.keys else ()
    frame(bar(screen.title, *(screen.progress or (0, 0))), *screen.body, *hints)


def frame(*parts):
    """Draw a whole screen in one write, over the old one, so it does not flicker or scroll."""
    global _frames
    text = indent("\n".join(parts))
    if TTY:
        sys.stdout.write("\033[H" + text.replace("\n", "\033[K\n") + "\033[K\n\033[J")
        sys.stdout.flush()
        _frames += 1
    else:
        print(text)


def good(text):
    show(green(f"✓ {text}"))


def bad(text):
    show(red(f"✗ {text}"))


def transcript(text="", end="\n"):
    """A line of the conversation itself. It runs at column 0, apart from the screen's margin."""
    _out(text, end=end)


def reserve():
    """Leave the current line empty, to be filled in later by fill(); return where it is."""
    spot = (_frames, _row)
    if TTY:
        _out()
    return spot


def fill(spot, text):
    """Write a line of the conversation on a line left by reserve(), without moving on.

    When that is not possible (no terminal, scrolled away, a new screen, or too wide for one line),
    it is written here instead, as transcript() would.
    """
    rows_up = _row - spot[1] if spot else 0
    columns, rows = shutil.get_terminal_size()
    if TTY and spot and spot[0] == _frames and 0 < rows_up < rows and width(ESCAPES.sub("", text)) < columns:
        # save the cursor, go up to the empty line, write, come back: nothing scrolls, so the count still holds
        sys.stdout.write(f"\0337\033[{rows_up}A\r{text}\0338")
        sys.stdout.flush()
    else:
        transcript(text)


def note(text):
    """A quiet line of extra information."""
    show(dim(text))


def keys(**labels):
    """Format a line of key hints; underscore names: enter, any letter."""
    return dim("   ".join(f"[{Common.key_names.get(k, k)}] {v}" for k, v in labels.items()))

