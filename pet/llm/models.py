import base64
import contextlib
import io
import json
import sys
import threading
import wave

from ..core.ports import SAMPLE_RATE, MalformedAnswer, ModelError, Truncated
from ..core.rules import AsrApi, Language, ModelKind
from ..core.text import printable
from .llama import MALFORMED, LlamaServer, post, post_form, stream

# Separate slots keep the chat prompt cached while corrections run (llama-server started here only).
CHAT_SLOT, CHECK_SLOT = 0, 1
LANGUAGE_NAMES = {Language.ENGLISH: "English", Language.CHINESE: "Chinese"}  # as the speech model writes them
# llama-server fits a model in the video memory free as it starts, so two at once would count the same memory. A Mac
# has one memory for everything, and room in it.
ONE_AT_A_TIME = sys.platform == "win32"
CHAT_TEMPERATURE = 0.7
TRANSCRIPT_TOKENS = 300


class Endpoint:
    def __init__(self, base, spec, started):
        self.base, self.started = base, started
        self.headers = {"Authorization": f"Bearer {spec.key}"} if spec.key else {}
        self.extra = {"model": spec.name} if spec.name else {}
        self.api = spec.api

    def body(self, slot=None, **fields):
        return {**fields, **self.extra, **({"id_slot": slot} if self.started and slot is not None else {})}


class ServerModels:
    """Models on servers of our own start in the background, so the menu comes up at once."""

    def __init__(self, specs, logs, on_load=lambda: None):
        self.specs = dict(specs)  # by kind
        self.kinds = tuple(specs)  # the ones this app runs: only the chat model where nothing is heard
        self.logs, self.on_load = logs, on_load
        self._endpoints = dict.fromkeys(ModelKind)
        self._opening = {kind: threading.Lock() for kind in ModelKind}
        self._servers = {}  # guarded by _guard so stopping never waits for a start
        self._guard = threading.Lock()
        self._started = self._closed = False

    def start(self):
        self._started = True
        for kind in self.kinds:
            self._warm(kind)

    def _warm(self, kind):
        if self.specs[kind].file:
            threading.Thread(target=self._try_open, args=(kind,), daemon=True).start()

    def _try_open(self, kind):
        with contextlib.suppress(ModelError):  # a model that fails here is tried again, in view, when needed
            self._endpoint(kind, quiet=True)

    def ensure(self):
        for kind in self.kinds:
            self._endpoint(kind)

    def _endpoint(self, kind, quiet=False):
        if ONE_AT_A_TIME and kind == ModelKind.ASR and ModelKind.LLM in self.specs and not self._endpoints[kind]:
            with contextlib.suppress(ModelError):  # the chat model first: it gains the most from the memory
                self._endpoint(ModelKind.LLM, quiet)
        told = False
        lock = self._opening[kind]
        if not lock.acquire(blocking=False):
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
        args = ["--mmproj", spec.projector] if kind == ModelKind.ASR else ["--reasoning", "off"]
        if spec.device:
            args += ["--device", spec.device]
        server = {} if kind == ModelKind.ASR else {"slots": 2, "context": 8192}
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

    def use(self, kind, spec):
        self._stop(kind)  # a server still loading stops too, so the wait below is short
        with self._opening[kind]:
            self._stop(kind)
            self.specs[kind], self._endpoints[kind] = spec, None
        if self._started:
            self._warm(kind)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        with self._guard:
            self._closed = True
        for kind in ModelKind:
            self._stop(kind)

    def transcribe(self, samples, language=Language.ENGLISH):
        asr = self._endpoint(ModelKind.ASR)
        if asr.api == AsrApi.TRANSCRIPTIONS:
            r = post_form(asr.base + "/audio/transcriptions",
                          {**asr.extra, "language": language, "response_format": "json"},
                          {"file": ("speech.wav", wav_bytes(samples))}, headers=asr.headers)
            return printable(_text(r, "text"))
        audio = base64.b64encode(wav_bytes(samples)).decode()
        r = post(asr.base + "/chat/completions", asr.body(
            temperature=0, max_tokens=TRANSCRIPT_TOKENS,
            messages=[
                {"role": "user", "content": [
                    {"type": "input_audio", "input_audio": {"data": audio, "format": "wav"}}]},
                # Prefill the model's own header to force the language; accented English can be heard as Chinese.
                {"role": "assistant", "content": f"language {LANGUAGE_NAMES[language]}<asr_text>"}]),
            headers=asr.headers)
        return printable(_answer(r).split("<asr_text>")[-1]).strip()

    def chat(self, messages, max_tokens):
        llm = self._endpoint(ModelKind.LLM)
        pieces = stream(llm.base + "/chat/completions",
                        llm.body(CHAT_SLOT, temperature=CHAT_TEMPERATURE, max_tokens=max_tokens, messages=messages),
                        headers=llm.headers)
        return (printable(piece) for piece in pieces)

    def ask(self, system, user, schema, max_tokens, temperature):
        llm = self._endpoint(ModelKind.LLM)
        r = post(llm.base + "/chat/completions", llm.body(
            CHECK_SLOT, temperature=temperature, max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}),
            headers=llm.headers)
        if cut_short(r):  # asked again, it would stop at about the same place
            raise Truncated("the answer stopped at its token limit")
        try:
            answer = json.loads(_answer(r))
        except ValueError as e:
            raise MalformedAnswer(f"not JSON: {e}") from e
        if not isinstance(answer, dict):
            raise MalformedAnswer(f"not the JSON object asked for: {answer!r:.80}")
        # Not every server enforces the schema; an answer that breaks it must not reach the learner's records.
        if problem := unlike(answer, schema):
            raise MalformedAnswer(f"{problem}: {answer!r:.80}")
        return cleaned(answer, schema)


TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int, "number": (int, float)}


def unlike(value, schema, where="answer"):
    """What in the value breaks the schema, as far as the tasks use schemas; None if nothing does."""
    if "enum" in schema:
        return None if value in schema["enum"] else f"{where} is not one of {schema['enum']}"
    kind = TYPES.get(schema.get("type"))
    if kind and (not isinstance(value, kind) or isinstance(value, bool) and schema["type"] != "boolean"):
        return f"{where} is not {schema['type']}"
    if isinstance(value, dict):
        if missing := set(schema.get("required", ())) - set(value):
            return f"{where} lacks {sorted(missing)}"
        return next(filter(None, (unlike(value[k], s, f"{where}.{k}") for k, s in schema.get("properties", {}).items()
                                  if k in value)), None)
    if isinstance(value, list) and len(value) > schema.get("maxItems", len(value)):
        return f"{where} has more than {schema['maxItems']} items"
    if isinstance(value, list) and "items" in schema:
        return next(filter(None, (unlike(v, schema["items"], f"{where}[{i}]") for i, v in enumerate(value))), None)
    return None


def cleaned(value, schema=None):
    # Fields a strict schema leaves out are dropped, not refused: a server that does not enforce it may add some.
    schema = schema or {}
    if isinstance(value, str):
        return printable(value)
    if isinstance(value, dict):
        fields = schema.get("properties", {})
        return {k: cleaned(v, fields.get(k)) for k, v in value.items()
                if k in fields or schema.get("additionalProperties") is not False}
    if isinstance(value, list):
        return [cleaned(v, schema.get("items")) for v in value]
    return value


def _text(response, *path):
    try:
        for key in path:
            response = response[key]
    except MALFORMED as e:
        raise ModelError(f"unexpected response: {e!r}") from e
    if not isinstance(response, str):
        raise ModelError(f"unexpected response: {response!r:.80}")
    return response.strip()


def cut_short(response):
    try:
        return response["choices"][0].get("finish_reason") == "length"
    except MALFORMED:
        return False


def _answer(response):
    return _text(response, "choices", 0, "message", "content")


def wav_bytes(samples):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(samples.tobytes())
    return buf.getvalue()
