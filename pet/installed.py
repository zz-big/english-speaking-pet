import os
import subprocess
import sys
from pathlib import Path

from .config import CODE, HOME, PACKAGED

BREAKAWAY = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB: it must outlive the job app.py puts the app in


class Installed:
    """The packaged app where it was put, and taking it away again."""

    def __init__(self, executable, home=HOME, platform=sys.platform):
        self.home, self.windows = home, platform == "win32"
        # On macOS the program is Taotao.app/Contents/MacOS/Taotao.
        self.app = executable.parents[2] if platform == "darwin" else executable.parent

    @classmethod
    def here(cls):
        """None when run from source, which is not to be taken away."""
        return cls(Path(sys.executable).resolve()) if PACKAGED else None

    def remove(self, forget):
        """Starts the uninstaller, which waits for the app to end: the caller ends it. `forget`: the learning records
        and their backups go too."""
        if self.windows:
            command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                       str(CODE / "scripts/windows/uninstall.ps1")]
        else:
            command = ["/bin/sh", str(CODE / "scripts/uninstall.sh")]
        subprocess.Popen([*command, str(self.app), str(self.home), str(os.getpid()), "forget" if forget else "keep"],
                         cwd=Path.home(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True,
                         creationflags=BREAKAWAY | subprocess.CREATE_NO_WINDOW if self.windows else 0)
