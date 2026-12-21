import http.client
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path

from ..core.ports import ModelError, Truncated


# Only the request and the reading of the reply are guarded with these, so a bug of our own still shows as one.
UNREACHABLE = (OSError, http.client.HTTPException, ValueError)
# Guards parsing only, for the same reason.
MALFORMED = (KeyError, IndexError, TypeError, AttributeError, ValueError)


def _request(url, body, headers=None):
    headers = {"Content-Type": "application/json", **(headers or {})}
    return urllib.request.Request(url, json.dumps(body).encode(), headers)


def _send(request, timeout):
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            return json.load(r)
    except UNREACHABLE as e:
        raise ModelError(f"{request.full_url}: {e}") from e


def post(url, body, timeout=120, headers=None):
    return _send(_request(url, body, headers), timeout)


def form(fields, files):
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in fields.items()]
    for k, (filename, data) in files.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{filename}"\r\n'
                     f"Content-Type: application/octet-stream\r\n\r\n".encode() + data + b"\r\n")
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def post_form(url, fields, files, timeout=120, headers=None):
    body, content_type = form(fields, files)
    return _send(urllib.request.Request(url, body, {"Content-Type": content_type, **(headers or {})}), timeout)


def stream(url, body, timeout=120, headers=None):
    try:
        reply = urllib.request.urlopen(_request(url, {**body, "stream": True}, headers), timeout=timeout)
    except UNREACHABLE as e:
        raise ModelError(f"{url}: {e}") from e
    with reply:
        yield from pieces_of(reply, url)


def pieces_of(reply, url=""):
    lines, cut = iter(reply), False
    while True:
        try:
            line = next(lines)
        except StopIteration:
            break
        except UNREACHABLE as e:
            raise ModelError(f"{url}: {e}") from e
        try:
            line = line.decode().strip()
            if not line.startswith("data: ") or line == "data: [DONE]":
                continue
            choices = json.loads(line[6:]).get("choices", [])
            pieces = [choice["delta"].get("content") for choice in choices]
            cut = cut or any(choice.get("finish_reason") == "length" for choice in choices)
        except MALFORMED as e:
            raise ModelError(f"{url}: unexpected stream: {e}") from e
        yield from (piece for piece in pieces if piece)
    if cut:
        raise Truncated(f"{url}: stopped at the token limit")


DETACHED = {"start_new_session": True, "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)}  # nor open a console window of its own beside the app


# The server's input is a pipe only the app holds: closed, by `stop` or by the app's end however it comes, killed too,
# it ends the server. The shell becomes the server, so the process is the server itself. Windows has the job app.py
# sets up instead.
WITH_US = """exec 3<&0
(read -r _ <&3
case $(ps -o command= -p $$ || cat /proc/$$/cmdline) in *llama-server*) kill $$;; esac) >/dev/null 2>&1 &
exec "$@" </dev/null 3<&-"""


class LlamaServer:
    def __init__(self, *args, log_path, slots=1, context=4096):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.base = f"http://127.0.0.1:{port}"
        with open(self.log_path, "w") as log:
            # Own session: Ctrl+C in the terminal must not kill the server mid-request; the app stops it on exit.
            command = [] if sys.platform == "win32" else ["/bin/sh", "-c", WITH_US, "sh"]
            try:
                if not shutil.which("llama-server"):
                    raise FileNotFoundError("not found")
                self.proc = subprocess.Popen(
                    [*command, "llama-server", "--host", "127.0.0.1", "--port", str(port), "--offline", "--no-ui",
                     "-np", str(slots), "-c", str(context * slots), *map(str, args)],
                    stdin=subprocess.PIPE, stdout=log, stderr=log, **DETACHED)
            except OSError as e:  # not installed, or gone since setup
                raise ModelError(f"llama-server: {e}") from e

    def ready(self, timeout=180):
        deadline = time.monotonic() + timeout
        while True:
            if self.proc.poll() is not None or time.monotonic() > deadline:
                raise ModelError(f"llama-server did not start, see {self.log_path}")
            try:
                with urllib.request.urlopen(self.base + "/health", timeout=2):
                    return self.base
            except OSError:
                time.sleep(0.1)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
