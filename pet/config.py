import os
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from .core.model import About

CODE = Path(__file__).resolve().parent.parent  # in the packaged app, the folder its files are in
PACKAGED = getattr(sys, "frozen", False)


def _home():
    """The learner's records, the models and config.toml: beside the code when run from source, in a folder of their
    own for the packaged app, so that updating or moving it leaves them alone."""
    if not PACKAGED:
        return CODE
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "Taotao"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Taotao"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "taotao"


HOME = _home()


def about():
    project = _read(CODE / "pyproject.toml")["project"]
    return About(project["version"], project.get("urls", {}).get("Repository", ""))


LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
ASR_APIS = ("chat", "transcriptions")


class ConfigError(Exception): ...


@dataclass(frozen=True)
class Model:
    file: Path | None = None
    projector: Path | None = None
    url: str = ""
    name: str = ""
    api: str = "chat"
    key: str = ""

    @property
    def host(self):
        return urlparse(self.url).hostname or ""

    @property
    def remote(self):
        return bool(self.url) and self.host not in LOCAL_HOSTS


@dataclass(frozen=True)
class Choice:
    id: str
    label: str
    model: Model


@dataclass(frozen=True)
class Config:
    root: Path
    user_db: Path
    content_db: Path
    backups: Path
    logs: Path
    asr_choices: tuple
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
    def from_env(cls, root=None):
        library = (root or CODE) / "data" / "content.db"
        root = root or HOME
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
            content_db=library,
            # Where the learner finds them; not Documents, which many computers copy to a cloud.
            backups=Path(os.environ["PET_DB"]).parent / "backups" if "PET_DB" in os.environ else Path.home() / "Taotao",
            logs=root / "logs",
            asr_choices=_choices(table.get("asr"), builtin_asr, root, speech=True),
            llm_choices=_choices(table.get("llm"), builtin_llm, root, speech=False),
            mic_input=os.environ.get("PET_MIC", "" if sys.platform == "win32" else "-f avfoundation -i :default"))


def _read(path):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from e


def _choices(section, builtin, root, speech):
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
