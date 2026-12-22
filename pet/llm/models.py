import base64
import contextlib
import io
import json
import threading
import time
import wave
from collections import Counter

from ..core.ports import SAMPLE_RATE, MalformedAnswer, ModelError, Truncated
from ..core.rules import AsrApi, Backend, Language, ModelKind
from ..core.text import printable
from .llama import MALFORMED, LlamaServer, post, post_form, stream

# Separate slots keep the chat prompt cached while corrections run (llama-server started here only).
CHAT_SLOT, CHECK_SLOT = 0, 1
LANGUAGE_NAMES = {Language.ENGLISH: "English", Language.CHINESE: "Chinese"}  # as the speech model writes them
CHAT_TEMPERATURE = 0.7
TRANSCRIPT_TOKENS = 300
FOLDED_SECONDS = 2
AWAY_SECONDS = 30
IDLE_SECONDS = 300
# llama-server keeps up to 8 GB of past prompts unless told otherwise. Instructions come back; recordings never do.
CACHE_MB = {ModelKind.LLM: 512, ModelKind.ASR: 0}


class Stopped(ModelError):
    """The app stopped a server while it loaded: no reason to try another device."""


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

    def __init__(self, specs, logs, on_load=lambda on: None, *, folded=False, one_at_a_time=False,
                 hardware=None):
        """`on_load` hears True when the learner starts to wait for a model and False when that wait is over.
        `one_at_a_time`: llama-server fits a model in the video memory free as it starts, so two at once would count
        the same memory. `hardware` picks what they run on; llama-server does without it."""
        self.specs = dict(specs)  # by kind
        self.kinds = tuple(specs)  # the ones this app runs: only the chat model where nothing is heard
        self.logs, self.on_load, self.one_at_a_time = logs, on_load, one_at_a_time
        self._endpoints = dict.fromkeys(ModelKind)
        self._opening = {kind: threading.Lock() for kind in ModelKind}
        self._servers = {}  # guarded by _guard so stopping never waits for a start
        self._guard = threading.Lock()
        self._started = self._closed = False
        self._desktop = self._folded = folded
        self._lifecycle = threading.RLock()
        self._idle = {}
        self._active = Counter()
        self._wanted = set() if folded else set(self.kinds)
        self.hardware = hardware
        self._testing = False
        self._warming = set()

    def start(self):
        with self._lifecycle:
            self._started = True
            if not self._closed and not self._testing:
                for kind in self.kinds:
                    if kind in self._wanted:
                        self._warm(kind)

    def demand(self, visible, language, speech):
        if not self._desktop:
            return
        with self._lifecycle:
            self._folded = not visible
            self._wanted = set()
            if visible and language:
                self._wanted.add(ModelKind.LLM)
            if visible and speech:
                self._wanted.add(ModelKind.ASR)
            for kind in self.kinds:
                self._schedule_stop(kind)
            if self._started:
                self.start()

    def _schedule_stop(self, kind):
        if timer := self._idle.pop(kind, None):
            timer.cancel()
        if (not self._desktop or self._closed or self._testing or self._active[kind]
                or kind not in self._servers):
            return
        delay = FOLDED_SECONDS if self._folded else IDLE_SECONDS if kind in self._wanted else AWAY_SECONDS
        timer = self._idle[kind] = threading.Timer(delay, self._unload, args=(kind,))
        timer.daemon = True
        timer.start()

    def _unload(self, kind):
        with self._lifecycle:
            if self._idle.get(kind) is not threading.current_thread():
                return
            del self._idle[kind]
            self._stop(kind)
            self._endpoints[kind] = None

    @contextlib.contextmanager
    def _busy(self, kind=ModelKind.LLM):
        with self._lifecycle:
            if self._testing or self._closed:
                raise ModelError("models unavailable")
            self._active[kind] += 1
            self._schedule_stop(kind)
        try:
            yield
        finally:
            with self._lifecycle:
                self._active[kind] -= 1
                if not self._active[kind]:
                    del self._active[kind]
                self._schedule_stop(kind)

    def _warm(self, kind):
        with self._lifecycle:
            if self.specs[kind].file and not self._endpoints[kind] and kind not in self._warming:
                self._warming.add(kind)
                threading.Thread(target=self._try_open, args=(kind,), daemon=True).start()

    def _try_open(self, kind):
        try:
            with contextlib.suppress(ModelError), self._busy(kind):
                if kind in self._wanted:
                    self._endpoint(kind, quiet=True)
        finally:
            with self._lifecycle:
                self._warming.discard(kind)

    def ensure(self):
        for kind in self.kinds:
            if not self._desktop or kind == ModelKind.LLM:
                with self._busy(kind):
                    self._endpoint(kind)

    def _endpoint(self, kind, quiet=False):
        if (self.one_at_a_time and kind == ModelKind.ASR and ModelKind.LLM in self._wanted
                and not self._endpoints[kind]):
            with contextlib.suppress(ModelError), self._busy(ModelKind.LLM):
                self._endpoint(ModelKind.LLM, quiet)
        told = False
        lock = self._opening[kind]
        if not lock.acquire(blocking=False):
            if not quiet:
                self.on_load(True)
                told = True
            lock.acquire()
        try:
            if self._died(kind):
                self._stop(kind)
                self._endpoints[kind] = None
            if not self._endpoints[kind]:
                spec = self.specs[kind]
                if spec.file and not quiet and not told:
                    self.on_load(True)
                    told = True
                self._endpoints[kind] = self._open(kind, spec)
            return self._endpoints[kind]
        finally:
            lock.release()
            if told:
                self.on_load(False)

    def _died(self, kind):
        server = self._servers.get(kind)
        return bool(self._endpoints[kind] and server and not server.running())

    def _open(self, kind, spec):
        if not spec.file:
            return Endpoint(spec.url, spec, started=False)
        if not self.hardware or spec.device:
            return self._launch(kind, spec)
        hw = self.hardware
        hw.scan(self.specs)
        for device in hw.candidates():
            try:
                endpoint = self._launch(kind, spec, device)
            except Stopped:
                raise
            except ModelError:
                if device.backend == Backend.CPU:
                    raise
            else:
                hw.selected[kind] = device
                return endpoint
        raise ModelError("no available backend")

    def _launch(self, kind, spec, device=None):
        args = ["--mmproj", spec.projector] if kind == ModelKind.ASR else ["--reasoning", "off"]
        args += ["--cache-ram", CACHE_MB[kind]]
        if spec.device:
            args += ["--device", spec.device]
        server = {} if kind == ModelKind.ASR else {"slots": 2, "context": 8192}
        if device:
            args += ["--device", device.id]
            server["executable"] = device.executable
        with self._guard:
            if self._closed:
                raise Stopped("the app is closing")
            self._servers[kind] = LlamaServer("-m", spec.file, *args, log_path=self.logs / f"{kind}.log", **server)
            process = self._servers[kind]
        try:
            return Endpoint(process.ready() + "/v1", spec, started=True)
        except ModelError as e:
            if self._servers.get(kind) is not process:
                raise Stopped(str(e)) from e
            self._stop(kind)
            raise

    def _stop(self, kind):
        with self._guard:
            server = self._servers.pop(kind, None)
        if self.hardware:
            self.hardware.selected.pop(kind, None)
        if server:
            server.stop()

    @property
    def busy(self):
        return bool(self._active or self._testing or self._warming)

    def configure(self, mode=None):
        hw = self.hardware
        with self._lifecycle:
            if self.busy or self._closed:
                raise ModelError("models busy")
            self._testing = True
            for kind in self.kinds:
                self._schedule_stop(kind)
        previous = hw.mode, hw.recommended, hw.checked
        try:
            hw.scan(self.specs, force=mode is None)
            if mode is not None and mode != Backend.AUTO and mode not in hw.available:
                raise ModelError("backend unavailable")
            for kind in self.kinds:
                if self.specs[kind].file and not self.specs[kind].device:
                    self._stop(kind)
                    self._endpoints[kind] = None
            if mode is None:
                spec = self.specs[ModelKind.LLM]
                if spec.file and not spec.device:
                    scores = {}
                    for device in hw.available.values():
                        yield device.backend
                        try:
                            scores[device.backend] = self._measure(spec, device)
                        except ModelError:
                            if self._closed:
                                raise
                    if not scores:
                        raise ModelError("all devices failed")
                    hw.recommended = min(scores, key=scores.get)
            else:
                hw.mode = mode
            hw.save()
        except ModelError:
            hw.mode, hw.recommended, hw.checked = previous
            raise
        finally:
            with self._lifecycle:
                self._testing = False
                for kind in self.kinds:
                    self._schedule_stop(kind)
                if self._started and not self._closed:
                    self.start()

    def _measure(self, spec, device):
        try:
            endpoint = self._launch(ModelKind.LLM, spec, device)
            url = endpoint.base.removesuffix("/v1") + "/completion"
            query = dict(prompt="A short English conversation. " * 12, temperature=0, ignore_eos=True,
                         cache_prompt=False)
            post(url, dict(query, n_predict=2), timeout=45)
            start = time.perf_counter()
            post(url, dict(query, n_predict=24), timeout=45)
            return time.perf_counter() - start
        finally:
            self._stop(ModelKind.LLM)

    def use(self, kind, spec):
        with self._busy(kind):
            self._stop(kind)  # a server still loading stops too, so the wait below is short
            with self._opening[kind]:
                self._stop(kind)
                if self.hardware and self.specs[kind] != spec:
                    self.hardware.available = {}
                self.specs[kind], self._endpoints[kind] = spec, None
            if self._started and kind in self._wanted:
                self._warm(kind)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def close(self):
        with self._guard:
            self._closed = True
        with self._lifecycle:
            for kind in self.kinds:
                self._schedule_stop(kind)
        for kind in ModelKind:
            self._stop(kind)

    def transcribe(self, samples, language=Language.ENGLISH):
        with self._busy(ModelKind.ASR):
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
        with self._busy():
            llm = self._endpoint(ModelKind.LLM)
            pieces = stream(llm.base + "/chat/completions",
                            llm.body(CHAT_SLOT, temperature=CHAT_TEMPERATURE, max_tokens=max_tokens, messages=messages),
                            headers=llm.headers)
            yield from (printable(piece) for piece in pieces)

    def ask(self, system, user, schema, max_tokens, temperature):
        with self._busy():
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
