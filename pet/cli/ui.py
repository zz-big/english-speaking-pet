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
    start = "".join(f"\033[{c}m" for c in codes)
    return lambda text: f"{start}{text}\033[0m" if TTY else str(text)


bold, dim, green, red, blue = _style(1), _style(2), _style(32), _style(31), _style(34)
focus = _style(1, 34)
typed = _style(1, 32)
_pending = []
_saved = None
INDENT = "  "  # callers never write it themselves
NAMES = {"\r": "enter", "\n": "enter", " ": "enter", "\x7f": "back", "\b": "back", "\x1b": "esc", "\t": "tab"}
ESCAPES = re.compile(r"\033(?:\[[0-9;?]*[A-Za-z]|[78])")
# Terminal rows written since the start, so that fill() can find a line left by reserve().
# Everything written goes through _out(), which keeps the count.
_row = _col = 0
_frames = 0  # a new frame clears the screen, and with it every reserved line


def _advance(text):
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
    """Stays on between keys, so typing ahead is neither lost nor printed."""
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
    return "\n".join(INDENT + line if line else line for line in str(text).split("\n"))


def show(*lines):
    _out(indent("\n".join(map(str, lines))))


def key(prompt="", timeout=None, echo=True, margin=True):
    """echo=False leaves the cursor alone, for screens that redraw in place."""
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
    _pending.clear()
    _line_mode()
    prompt = indent(prompt) if margin else prompt
    text = input(prompt)
    if TTY:
        _advance(f"{prompt}{text}\n")  # the terminal echoed what was typed
    return printable(text).strip()


PASTE_ON, PASTE_OFF = "\033[?2004h", "\033[?2004l"
PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"
OTHER_KEY = re.compile(r"\x1b\[[0-9;]*[~A-Za-z]?|\x1b.?")


def paste(preview):
    """Text pasted or typed, shown as it comes by preview(text) -> Screen; Enter keeps it, Esc drops it (None).
    Keys are read raw: a terminal's line editing would cut long lines short. The terminal marks what is pasted
    (bracketed paste), so a newline inside it is text and only Enter pressed on its own keeps the text."""
    if not TTY:
        text = sys.stdin.read()
        draw(preview(text))
        return text
    _pending.clear()
    _key_mode()
    sys.stdout.write(PASTE_ON)
    fd, raw = sys.stdin.fileno(), bytearray()
    draw(preview(""))
    try:
        while chunk := os.read(fd, 65536):
            if chunk == b"\x1b":
                return None
            if chunk in (b"\r", b"\n") and pasted(raw.decode(errors="ignore")).strip():
                break
            done = b"\x04" in chunk
            raw += chunk[:chunk.index(b"\x04")] if done else chunk
            draw(preview(pasted(raw.decode(errors="ignore"))))
            if done:
                break
    finally:
        sys.stdout.write(PASTE_OFF)
        sys.stdout.flush()
    return pasted(raw.decode(errors="ignore"))


def pasted(raw):
    """The text in what the terminal sent: paste marks and other keys dropped, backspace applied. Read again from
    the start each time, so a mark split between two reads is whole by the end."""
    out, i = [], 0
    while i < len(raw):
        if raw.startswith(PASTE_START, i) or raw.startswith(PASTE_END, i):
            i += len(PASTE_START)
        elif raw[i] == "\x1b":
            i += len(OTHER_KEY.match(raw, i).group())
        elif raw[i] in "\x7f\b":
            out = out[:-1]
            i += 1
        elif raw.startswith("\r\n", i):
            i += 1
        else:
            out.append("\n" if raw[i] == "\r" else raw[i])
            i += 1
    return "".join(out)


def size():
    columns, rows = shutil.get_terminal_size()
    return columns, rows


def bar(title, done=0, total=0):
    dots = f"  {blue('━' * done)}{dim('━' * (total - done) + f'  {done}/{total}')}" if total else ""
    return f"\n{bold(title)}{dots}\n"


def draw(screen: Screen):
    hints = ("", keys(**screen.keys)) if screen.keys else ()
    frame(bar(screen.title, *(screen.progress or (0, 0))), *screen.body, *hints)


def frame(*parts):
    """One write over the old screen, so it does not flicker or scroll."""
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
    """The conversation runs at column 0, apart from the screen's margin."""
    _out(text, end=end)


def reserve():
    spot = (_frames, _row)
    if TTY:
        _out()
    return spot


def fill(spot, text):
    rows_up = _row - spot[1] if spot else 0
    columns, rows = shutil.get_terminal_size()
    if TTY and spot and spot[0] == _frames and 0 < rows_up < rows and width(ESCAPES.sub("", text)) < columns:
        # save the cursor, go up to the empty line, write, come back: nothing scrolls, so the count still holds
        sys.stdout.write(f"\0337\033[{rows_up}A\r{text}\0338")
        sys.stdout.flush()
    else:
        transcript(text)


def note(text):
    show(dim(text))


def keys(**labels):
    return dim("   ".join(f"[{Common.key_names.get(k, k)}] {v}" for k, v in labels.items()))

