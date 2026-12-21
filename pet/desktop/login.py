import plistlib
import shutil
import sys
from pathlib import Path

from ..texts import Menu

ROOT = Path(__file__).resolve().parents[2]


class Login:
    """Opening the installed app when the learner logs in to the computer. What the system has is the only record of
    it, so the switch is right even after the learner removes it in the system's own settings. Only the installed app:
    a program started by the system from the source folder would have no name to ask for the microphone under."""

    def __init__(self, home=None, root=ROOT, windows=sys.platform == "win32"):
        home = home or Path.home()
        if windows:
            programs = home / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs"
            self.app = programs / f"{Menu.title}.lnk"  # made by scripts/windows/install.ps1
            self.entry = programs / "Startup" / self.app.name
            self.ready = self.app.exists()
        else:
            self.app = home / "Applications" / f"{Menu.title}.app"  # made by scripts/install.sh
            self.entry = home / "Library/LaunchAgents" / "local.taotao.login.plist"
            start = self.app / "Contents/MacOS/pet"
            self.ready = start.exists() and f'"{root}/' in start.read_text()
        self.windows = windows

    @property
    def on(self):
        return self.entry.exists()

    def set(self, on):
        if not on:
            self.entry.unlink(missing_ok=True)
            return
        self.entry.parent.mkdir(parents=True, exist_ok=True)
        if self.windows:
            shutil.copyfile(self.app, self.entry)
        else:
            self.entry.write_bytes(plistlib.dumps({
                "Label": self.entry.stem, "ProgramArguments": ["/usr/bin/open", str(self.app)], "RunAtLoad": True}))
