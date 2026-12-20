import os
import sys

if sys.platform == "win32":
    import ctypes
    import msvcrt
    import time
    from ctypes import wintypes

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.GetStdHandle.restype = wintypes.HANDLE
    _kernel.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel.ReadConsoleW.argtypes = [wintypes.HANDLE, ctypes.c_wchar_p, wintypes.DWORD,
                                     ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    _IN, _OUT = _kernel.GetStdHandle(-10), _kernel.GetStdHandle(-11)
    _LINE, _ECHO, _VT_INPUT, _VT_OUTPUT = 0x2, 0x4, 0x200, 0x4
    _saved = None

    def _mode(handle):
        mode = wintypes.DWORD()
        return mode.value if _kernel.GetConsoleMode(handle, ctypes.byref(mode)) else None

    def prepare():
        """The old console host shows colours and moves the cursor only when asked to."""
        if (mode := _mode(_OUT)) is not None:
            _kernel.SetConsoleMode(_OUT, mode | _VT_OUTPUT)

    def raw():
        global _saved
        if _saved is None and (mode := _mode(_IN)) is not None:
            _saved = mode
            # Processed input stays on, so Ctrl+C still works. VT input sends arrows and bracketed pastes as the
            # same escape sequences a terminal on macOS does, so ui.py reads both alike.
            _kernel.SetConsoleMode(_IN, (mode & ~(_LINE | _ECHO)) | _VT_INPUT)

    def restore():
        global _saved
        if _saved is not None:
            _kernel.SetConsoleMode(_IN, _saved)
            _saved = None

    def ready(timeout):
        end = time.monotonic() + timeout
        while not msvcrt.kbhit():
            if time.monotonic() >= end:
                return False
            time.sleep(0.02)
        return True

    def read(n):
        # ReadConsoleW, not os.read: the console's byte reads depend on its code page and drop Chinese input.
        buffer, got = ctypes.create_unicode_buffer(n), wintypes.DWORD()
        if not _kernel.ReadConsoleW(_IN, buffer, n, ctypes.byref(got), None):
            return b""
        return utf8(buffer[:got.value])

else:
    import select
    import termios
    import tty

    _saved = None

    def prepare():
        pass

    def raw():
        global _saved
        if _saved is None:
            fd = sys.stdin.fileno()
            _saved = termios.tcgetattr(fd)
            tty.setcbreak(fd, termios.TCSADRAIN)  # Ctrl+C still works

    def restore():
        global _saved
        if _saved is not None:
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, _saved)
            _saved = None

    def ready(timeout):
        return bool(select.select([sys.stdin.fileno()], [], [], timeout)[0])

    def read(n):
        return os.read(sys.stdin.fileno(), n)


def utf8(units):
    """UTF-8 for UTF-16 code units, joining surrogate pairs; half of a pair becomes U+FFFD."""
    return units.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace").encode()
