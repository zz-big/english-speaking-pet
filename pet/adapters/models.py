"""Speech recognition and the conversation model, each a file run on llama-server or a server already running.
Implements ports.Models.

A model is described by an object with file, projector, url, name, api and key (pet.config.Model):
with a file, the app starts llama-server for it; with a url, it talks to that OpenAI-compatible server.
"""
import base64
import contextlib
import json
import threading

from ..core.ports import ModelError
from ..core.text import printable
from .audio import wav_bytes
from .llama import MALFORMED, LlamaServer, post, post_form, stream

# Separate slots keep the chat prompt cached while corrections run (llama-server started here only).
CHAT_SLOT, CHECK_SLOT = 0, 1
LANGUAGE_CODES = {"English": "en", "Chinese": "zh"}
KINDS = ("asr", "llm")


class Endpoint:
    """Where one model answers, and what its requests carry."""

    def __init__(self, base, spec, started):
        self.base, self.started = base, started
        self.headers = {"Authorization": f"Bearer {spec.key}"} if spec.key else {}
        self.extra = {"model": spec.name} if spec.name else {}
        self.api = spec.api

    def body(self, slot=None, **fields):
        """A request body: the model name a server may need, and the cache slot on our own llama-server."""
        return {**fields, **self.extra, **({"id_slot": slot} if self.started and slot is not None else {})}


class ServerModels:
    """The two models, started with the app and stopped with it.

    `start` launches every model that runs on a server of our own in the background, so the menu comes up at once and
    a model is usually ready before it is needed; a call that comes earlier waits for it (`on_load` says so once).
    A model at a url is only talked to. Leaving the `with` block stops every server, even one still loading."""

    def __init__(self, asr, llm, logs, on_load=lambda: None):
        self.specs = {"asr": asr, "llm": llm}
        self.logs, self.on_load = logs, on_load
        self._endpoints = dict.fromkeys(KINDS)
        self._opening = {kind: threading.Lock() for kind in KINDS}  # one start at a time per model
        self._servers = {}  # kind: LlamaServer, guarded by _guard so stopping never waits for a start
        self._guard = threading.Lock()
        self._started = self._closed = False

    def start(self):
        """Start the models now, in the background."""
        self._started = True
        for kind in KINDS:
            self._warm(kind)

    def _warm(self, kind):
        if self.specs[kind].file:
            threading.Thread(target=self._try_open, args=(kind,), daemon=True).start()

    def _try_open(self, kind):
        with contextlib.suppress(ModelError):  # a model that fails here is tried again, in view, when needed
            self._endpoint(kind, quiet=True)

    def ensure(self):
        """Have both ready: a spoken answer is heard, then judged."""
        self._endpoint("asr")
        self._endpoint("llm")

    def _endpoint(self, kind, quiet=False):
        told = False
        lock = self._opening[kind]
        if not lock.acquire(blocking=False):  # still starting in the background
            if not quiet:
                self.on_load()
                told = True
            lock.acquire()
        try:
            if not self._endpoints[kind]:
                spec = self.specs[kind]
                if spec.file and not quiet and not told:
                    self.on_load()
                self._endpoints[kind] = self._open(kind, spec)
            return self._endpoints[kind]
        finally:
            lock.release()

    def _open(self, kind, spec):
        if not spec.file:
            return Endpoint(spec.url, spec, started=False)
        args = ["--mmproj", spec.projector] if kind == "asr" else ["--reasoning", "off"]
        server = {} if kind == "asr" else {"slots": 2, "context": 8192}
        with self._guard:
            if self._closed:
                raise ModelError("the app is closing")
            self._servers[kind] = LlamaServer("-m", spec.file, *args, log_path=self.logs / f"{kind}.log", **server)
        return Endpoint(self._servers[kind].ready() + "/v1", spec, started=True)

    def _stop(self, kind):
        with self._guard:
            server = self._servers.pop(kind, None)
        if server:
            server.stop()

    def use(self, asr=None, llm=None):
        """Switch to other models: the old server stops at once, the new one starts (in the background once the app
        has started)."""
        for kind, spec in (("asr", asr), ("llm", llm)):
            if spec:
                self._stop(kind)  # a server still loading stops too, so the wait below is short
                with self._opening[kind]:
                    self._stop(kind)
                    self.specs[kind], self._endpoints[kind] = spec, None
                if self._started:
                    self._warm(kind)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        with self._guard:
            self._closed = True
        for kind in KINDS:
            self._stop(kind)
        return False

    def transcribe(self, samples, language="English"):
        asr = self._endpoint("asr")
        if asr.api == "transcriptions":
            r = post_form(asr.base + "/audio/transcriptions",
                          {**asr.extra, "language": LANGUAGE_CODES[language], "response_format": "json"},
                          {"file": ("speech.wav", wav_bytes(samples))}, headers=asr.headers)
            return printable(_text(r, "text"))
        audio = base64.b64encode(wav_bytes(samples)).decode()
        r = post(asr.base + "/chat/completions", asr.body(
            temperature=0, max_tokens=300,
            messages=[
                {"role": "user", "content": [
                    {"type": "input_audio", "input_audio": {"data": audio, "format": "wav"}}]},
                # Prefill the model's own header to force the language; accented English can be heard as Chinese.
                {"role": "assistant", "content": f"language {language}<asr_text>"}]), headers=asr.headers)
        return printable(_answer(r).split("<asr_text>")[-1]).strip()

    def chat(self, messages, max_tokens=90):
        llm = self._endpoint("llm")
        pieces = stream(llm.base + "/chat/completions",
                        llm.body(CHAT_SLOT, temperature=0.7, max_tokens=max_tokens, messages=messages),
                        headers=llm.headers)
        return (printable(piece) for piece in pieces)

    def ask(self, system, user, schema, max_tokens=200):
        """One deterministic JSON answer."""
        llm = self._endpoint("llm")
        r = post(llm.base + "/chat/completions", llm.body(
            CHECK_SLOT, temperature=0, max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}),
            headers=llm.headers)
        try:
            answer = json.loads(_answer(r))
        except ValueError as e:
            raise ModelError(f"not JSON: {e}") from e
        if not isinstance(answer, dict):
            raise ModelError(f"not the JSON object asked for: {answer!r:.80}")
        if missing := set(schema.get("required", ())) - set(answer):
            raise ModelError(f"answer lacks {sorted(missing)}")
        return {k: printable(v) if isinstance(v, str) else v for k, v in answer.items()}


def _text(response, *path):
    """The text at `path` in a reply, or ModelError when the reply has another shape."""
    try:
        for key in path:
            response = response[key]
    except MALFORMED as e:
        raise ModelError(f"unexpected response: {e!r}") from e
    if not isinstance(response, str):
        raise ModelError(f"unexpected response: {response!r:.80}")
    return response.strip()


def _answer(response):
    return _text(response, "choices", 0, "message", "content")
