"""Where things are. The only module that reads the environment and the config file.

Models come built in (two files under models/, run on llama-server). config.toml can add others, one or
several per kind, and settings switches between them: see config.example.toml.
"""
import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
ASR_APIS = ("chat", "transcriptions")


class ConfigError(Exception):
    """config.toml asks for something that cannot work; the message says what."""


@dataclass(frozen=True)
class Model:
    """One model: a file the app runs on llama-server, or an OpenAI-compatible server already running."""
    file: Path | None = None
    projector: Path | None = None  # the audio projector a speech model on llama-server needs
    url: str = ""                  # the server's base, e.g. http://localhost:11434/v1
    name: str = ""                 # the model name the server expects, if it serves several
    api: str = "chat"              # speech only: audio in a chat message (chat) or /audio/transcriptions
    key: str = ""                  # API key, read from the environment variable the config names

    @property
    def host(self):
        return urlparse(self.url).hostname or ""

    @property
    def remote(self):
        """True when what is sent to this model leaves the computer."""
        return bool(self.url) and self.host not in LOCAL_HOSTS


@dataclass(frozen=True)
class Choice:
    """A model the learner can pick in settings. The built-in one has the id "builtin" and no label."""
    id: str
    label: str
    model: Model


@dataclass(frozen=True)
class Config:
    root: Path
    user_db: Path
    content_db: Path
    logs: Path
    asr_choices: tuple  # of Choice, the built-in first
    llm_choices: tuple
    mic_input: str
    voice: str = "Samantha"

    # Without a choice saved in settings: the first model config.toml adds, else the built-in one.
    @property
    def asr(self):
        return self.asr_choices[min(1, len(self.asr_choices) - 1)].model

    @property
    def llm(self):
        return self.llm_choices[min(1, len(self.llm_choices) - 1)].model

    @classmethod
    def from_env(cls, root=ROOT):
        data, models = root / "data", root / "models"
        path = Path(os.environ.get("PET_CONFIG", root / "config.toml"))
        table = _read(path) if path.exists() else {}
        unknown = set(table) - {"asr", "llm"}
        if unknown:
            raise ConfigError(f"{path}: unknown section {sorted(unknown)}")
        builtin_asr = Model(file=models / "qwen3-asr-1.7b" / "Qwen3-ASR-1.7B-Q8_0.gguf",
                            projector=models / "qwen3-asr-1.7b" / "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf")
        builtin_llm = Model(file=models / "qwen3.5-4b" / "Qwen3.5-4B-Q4_K_M.gguf")
        return cls(
            root=root,
            # PET_DB lets tests run the real program without touching real progress.
            user_db=Path(os.environ.get("PET_DB", data / "user.db")),
            content_db=data / "content.db",
            logs=root / "logs",
            asr_choices=_choices(table.get("asr"), builtin_asr, root, speech=True),
            llm_choices=_choices(table.get("llm"), builtin_llm, root, speech=False),
            # PET_MIC replaces the ffmpeg input, so a wav file can stand in for the microphone.
            mic_input=os.environ.get("PET_MIC", "-f avfoundation -i :default"))


def _read(path):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from e


def _choices(section, builtin, root, speech):
    """The built-in model, then those a config section adds: [llm] with keys for one model, or named
    tables [llm.<id>] for several. An optional label names a model in settings."""
    what = "asr" if speech else "llm"
    choices = [Choice("builtin", "", builtin)]
    if not section:
        return tuple(choices)
    named = {k: v for k, v in section.items() if isinstance(v, dict)}
    if named and len(named) != len(section):
        raise ConfigError(f"[{what}]: either keys for one model or [{what}.<name>] tables, not both")
    for id, table in (named or {"config": section}).items():
        if id == "builtin":
            raise ConfigError(f"[{what}.builtin]: that name is the built-in model's")
        choices.append(Choice(id, table.get("label", id if named else "config.toml"),
                              _model(table, root, speech, f"{what}.{id}" if named else what)))
    return tuple(choices)


def _model(section, root, speech, what):
    """The model one config table describes."""
    allowed = {"label", "file", "url", "model", "api_key_env"} | ({"projector", "api"} if speech else set())
    if unknown := set(section) - allowed:
        raise ConfigError(f"[{what}]: unknown key {sorted(unknown)}")
    if bool(section.get("file")) == bool(section.get("url")):
        raise ConfigError(f"[{what}]: give either file or url")
    key = ""
    if name := section.get("api_key_env"):
        key = os.environ.get(name, "")
        if not key:
            raise ConfigError(f"[{what}]: environment variable {name} is not set")
    if section.get("file"):
        if speech and not section.get("projector"):
            raise ConfigError(f"[{what}]: a speech model file needs its projector")
        return Model(file=root / section["file"], projector=root / section["projector"] if speech else None)
    api = section.get("api", "chat")
    if api not in ASR_APIS:
        raise ConfigError(f"[{what}]: api must be one of {ASR_APIS}")
    model = Model(url=section["url"].rstrip("/"), name=section.get("model", ""), api=api, key=key)
    url = urlparse(model.url)
    if url.scheme not in ("http", "https") or not url.hostname:
        raise ConfigError(f"[{what}]: url must start with http:// or https:// and name a server")
    if model.remote and url.scheme != "https":
        # Speech, text and any API key would cross the network readable by anyone on the way.
        raise ConfigError(f"[{what}]: a server on another computer needs https://")
    if url.query or url.fragment:
        raise ConfigError(f"[{what}]: url is the server's base, without ? or #")
    return model
