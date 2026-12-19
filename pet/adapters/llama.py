"""Run llama-server on localhost, and talk to it or any other OpenAI-compatible server."""
import http.client
import json
import socket
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

from ..core.ports import ModelError


# A server that is down, slow or broken: connection errors and timeouts, HTTP errors, a body that is not JSON.
# Only the request and the reading of the reply are guarded with these, so a bug of our own still shows as one.
UNREACHABLE = (OSError, http.client.HTTPException, ValueError)
# A reply of the wrong shape: a field missing, or of another type than asked for. Guards parsing only.
MALFORMED = (KeyError, IndexError, TypeError, AttributeError, ValueError)


def _request(url, body, headers=None):
    headers = {"Content-Type": "application/json", **(headers or {})}
    return urllib.request.Request(url, json.dumps(body).encode(), headers)


def _send(request, timeout):
    """The JSON reply to a request."""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            return json.load(r)
    except UNREACHABLE as e:
        raise ModelError(f"{request.full_url}: {e}") from e


def post(url, body, timeout=120, headers=None):
    return _send(_request(url, body, headers), timeout)


def form(fields, files):
    """A multipart/form-data body: `fields` name to text, `files` name to (filename, bytes).
    Return the body and its Content-Type."""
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
    """Yield text pieces of a streamed chat completion."""
    try:
        reply = urllib.request.urlopen(_request(url, {**body, "stream": True}, headers), timeout=timeout)
    except UNREACHABLE as e:
        raise ModelError(f"{url}: {e}") from e
    with reply:
        lines = iter(reply)
        while True:
            try:
                line = next(lines)
            except StopIteration:
                return
            except UNREACHABLE as e:  # the connection broke off mid-reply
                raise ModelError(f"{url}: {e}") from e
            try:
                line = line.decode().strip()
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                pieces = [choice["delta"].get("content") for choice in json.loads(line[6:]).get("choices", [])]
            except MALFORMED as e:
                raise ModelError(f"{url}: unexpected stream: {e}") from e
            yield from (piece for piece in pieces if piece)


class LlamaServer:
    """llama-server on a free local port. Creating one starts the process and returns at once; `ready` waits until
    it answers, `stop` ends it. Stopping a server that is still loading makes its `ready` fail."""

    def __init__(self, *args, log_path, slots=1, context=4096):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.base = f"http://127.0.0.1:{port}"
        with open(self.log_path, "w") as log:
            # Own session: Ctrl+C in the terminal must not kill the server mid-request; the app stops it on exit.
            self.proc = subprocess.Popen(
                ["llama-server", "--host", "127.0.0.1", "--port", str(port), "--offline", "--no-ui",
                 "-np", str(slots), "-c", str(context * slots), *map(str, args)],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)

    def ready(self, timeout=180):
        """Wait until the server answers; ModelError if it stops or takes too long."""
        deadline = time.time() + timeout
        while True:
            if self.proc.poll() is not None or time.time() > deadline:
                raise ModelError(f"llama-server did not start, see {self.log_path}")
            try:
                with urllib.request.urlopen(self.base + "/health", timeout=2):
                    return self.base
            except OSError:
                time.sleep(0.1)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
