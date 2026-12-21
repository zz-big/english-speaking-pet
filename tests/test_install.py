"""Leaving nothing behind: the model servers when the app is killed."""
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAND_IN = """#!/bin/sh
echo $$ >"$PID_FILE"
while :; do sleep 0.1; done
"""


def program(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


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


if __name__ == "__main__":
    unittest.main()
