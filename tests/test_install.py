"""Leaving nothing behind: the model servers when the app is killed, and what the installer put in place."""
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from pet.installed import Installed

ROOT = Path(__file__).resolve().parent.parent
STAND_IN = """#!/bin/sh
echo $$ >"$PID_FILE"
while :; do sleep 0.1; done
"""


def program(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class Name(unittest.TestCase):
    def test_macos_knows_the_app_by_one_name(self):
        """Python, shell and the package each write it out: they cannot share a constant."""
        name = "local.taotao"
        for path, use in (("packaging/taotao.spec", f'bundle_identifier="{name}"'),
                          ("packaging/build.py", f'identifier "{name}"'),
                          ("pet/desktop/login.py", f'"{name}.login.plist"'),
                          ("packaging/uninstall.sh", f"LaunchAgents/{name}.login.plist"),
                          ("packaging/uninstall.sh", f"reset Microphone {name} "),
                          ("packaging/uninstall.sh", f"WebKit/{name}\""),
                          ("packaging/uninstall.sh", f"Caches/{name}\"")):
            self.assertIn(use, (ROOT / path).read_text(encoding="utf-8"), path)


class WindowedStartup(unittest.TestCase):
    def test_terminal_module_imports_without_standard_streams(self):
        result = subprocess.run([sys.executable, "-c", """
import sys
sys.stdin = sys.stdout = None
from pet.cli import ui
assert not ui.TTY
"""], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipIf(sys.platform == "win32", "Windows ends them with a job")
class Servers(unittest.TestCase):
    def run_app(self, then):
        """An app that starts a server and does `then`; returns the app and the server's process id."""
        folder = Path(tempfile.mkdtemp())
        program(folder / "llama-server", STAND_IN)
        env = {**os.environ, "PATH": f"{folder}:{os.environ['PATH']}", "PID_FILE": str(folder / "pid")}
        app = subprocess.Popen([sys.executable, "-c", f"""
import sys, time
from pet.llm.llama import LlamaServer
server = LlamaServer(log_path=sys.argv[1])
while not open(sys.argv[2], "a+").seek(0, 2): time.sleep(0.02)
print("up", flush=True)
{then}
""", str(folder / "log"), str(folder / "pid")], env=env, cwd=ROOT, stdout=subprocess.PIPE, text=True)
        self.addCleanup(app.stdout.close)
        self.assertEqual(app.stdout.readline(), "up\n")
        return app, int((folder / "pid").read_text())

    def assert_ends(self, pid):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.02)
        os.kill(pid, signal.SIGKILL)
        self.fail("the server outlived the app")

    def test_a_killed_app_takes_its_server_with_it(self):
        app, server = self.run_app("time.sleep(30)")
        os.kill(server, 0)  # still running while the app is
        app.kill()
        app.wait()
        self.assert_ends(server)

    def test_stopping_ends_the_server(self):
        app, server = self.run_app("server.stop(); assert server.proc.poll() is not None")
        self.assertEqual(app.wait(10), 0)
        self.assert_ends(server)


@unittest.skipIf(sys.platform == "win32", "uninstall.ps1 has its own")
class Uninstall(unittest.TestCase):
    """The real script, on an app and a home folder made for the test."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.user = self.dir / "user"
        self.home, self.app = self.user / ".taotao", self.user / "Applications/Taotao.app"
        program(self.app / "Contents/MacOS/taotao-cli", "")
        for part in ("data/user.db", "models/m/a.gguf", "logs/app.log", "config.toml", ".DS_Store",
                     "backups/.DS_Store"):
            program(self.home / part, "the learner's")
        self.cli = self.user / ".local/bin/taotao"
        self.cli.parent.mkdir(parents=True)
        self.cli.symlink_to(self.app / "Contents/MacOS/taotao-cli")
        program(self.user / "Library/LaunchAgents/local.taotao.login.plist", f"<string>{self.app}</string>")
        for name in ("taotao-2026-01-01-100000.db", "notes.txt"):  # a copy, and a file of the learner's own
            program(self.home / "backups" / name, "")
        if sys.platform == "darwin":
            for folder in ("WebKit", "Caches"):
                program(self.user / "Library" / folder / "local.taotao/page", "")
        # Nothing of this computer's own is touched. The real tccutil fails once the app is gone.
        self.reset = self.dir / "reset"
        program(self.dir / "stand-ins/tccutil", f'#!/bin/sh\n[ -d "{self.app}" ] && echo "$*" >"{self.reset}"\n')
        program(self.dir / "stand-ins/osascript", "#!/bin/sh\n")
        self.app_running = subprocess.Popen(["sleep", "60"])
        self.addCleanup(self.app_running.wait)
        self.addCleanup(self.app_running.kill)

    def uninstall(self, records, app=None):
        env = {**os.environ, "HOME": str(self.user), "PATH": f"{self.dir}/stand-ins:{os.environ['PATH']}"}
        return subprocess.Popen(["/bin/sh", str(ROOT / "packaging/uninstall.sh"), str(app or self.app), str(self.home),
                                 str(self.app_running.pid), records], env=env, stderr=subprocess.PIPE, text=True)

    def left(self):
        return sorted(str(p.relative_to(self.user)) for p in self.user.rglob("*") if not p.is_dir() or p.is_symlink())

    def ended(self, script):
        script.communicate(timeout=30)
        return script.returncode

    def test_everything_goes_once_the_app_has_ended(self):
        before = self.left()
        script = self.uninstall("forget")
        time.sleep(0.3)
        self.assertEqual(self.left(), before)
        self.app_running.kill()
        self.app_running.wait()
        self.assertEqual(self.ended(script), 0)
        self.assertEqual(self.left(), [".taotao/backups/notes.txt"])
        if sys.platform == "darwin":
            self.assertEqual(self.reset.read_text(), "reset Microphone local.taotao\n")

    def test_the_copies_stay_when_the_records_are_kept(self):
        self.app_running.kill()
        self.app_running.wait()
        self.assertEqual(self.ended(self.uninstall("keep")), 0)
        self.assertEqual(self.left(), [".taotao/backups/notes.txt", ".taotao/backups/taotao-2026-01-01-100000.db",
                                       ".taotao/config.toml"])

    def test_only_the_app_is_taken_and_only_its_own_ways_in(self):
        self.app_running.kill()
        self.app_running.wait()
        before = self.left()
        self.assertEqual(self.ended(self.uninstall("forget", app=self.user / "Library")), 1)  # not the app
        self.assertEqual(self.left(), before)
        self.cli.unlink()
        program(self.cli, "another program")
        self.assertEqual(self.ended(self.uninstall("forget")), 0)
        self.assertEqual(self.left(), [".local/bin/taotao", ".taotao/backups/notes.txt"])

    def test_the_source_folder_cannot_be_uninstalled(self):
        self.assertIsNone(Installed.here())

    def test_the_whole_app_is_what_is_taken(self):
        inside = Path("/Applications/Taotao.app/Contents/MacOS/Taotao")
        self.assertEqual(Installed(inside, platform="darwin").app, Path("/Applications/Taotao.app"))
        self.assertEqual(Installed(Path("/opt/taotao/taotao-cli"), platform="linux").app, Path("/opt/taotao"))
