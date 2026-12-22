import os
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from .core.model import About
from .core.rules import AsrApi, ModelKind
from .llm.download import ASR_FILE, ASR_PROJECTOR, LLM_FILE

CODE = Path(__file__).resolve().parent.parent  # in the packaged app, the folder its files are in
PACKAGED = getattr(sys, "frozen", False)


# The learner's records and their backups, the models, the logs and config.toml: beside the code when run from source,
# in one folder of their own for the packaged app, so that updating or moving it leaves them alone.
HOME = Path.home() / ".taotao" if PACKAGED else CODE
CUDA_SERVER = CODE / "cuda" / "llama-server.exe"
MODELS, LOGS = "models", "logs"  # folders in it


def about():
    project = _read(CODE / "pyproject.toml")["project"]
    return About(project["version"], project.get("urls", {}).get("Repository", ""))


LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")


class ConfigError(Exception): ...


@dataclass(frozen=True)
class Model:
    file: Path | None = None
    projector: Path | None = None
    url: str = ""
    name: str = ""
    api: AsrApi = AsrApi.CHAT
    key: str = ""
    device: str = ""  # as llama-server names it; empty, it chooses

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
    choices: dict[ModelKind, tuple[Choice, ...]]  # the built-in one first
    mic_input: str

    def default(self, kind: ModelKind) -> Choice:
        """Without a choice saved in settings: the first model config.toml adds, else the built-in one."""
        builtin, *added = self.choices[kind]
        return added[0] if added else builtin

    @classmethod
    def from_env(cls, root=None):
        library = (root or CODE) / "data" / "content.db"
        root = root or HOME
        data, models = root / "data", root / MODELS
        path = Path(os.environ.get("PET_CONFIG", root / "config.toml"))
        table = _read(path) if path.exists() else {}
        unknown = set(table) - set(ModelKind)
        if unknown:
            raise ConfigError(f"{path}: unknown section {sorted(unknown)}")
        builtin = {ModelKind.LLM: Model(file=models / LLM_FILE.path),
                   ModelKind.ASR: Model(file=models / ASR_FILE.path, projector=models / ASR_PROJECTOR.path)}
        return cls(
            root=root,
            # PET_DB lets tests run the real program without touching real progress.
            user_db=Path(os.environ.get("PET_DB", data / "user.db")),
            content_db=library,
            backups=Path(os.environ["PET_DB"]).parent / "backups" if "PET_DB" in os.environ else root / "backups",
            logs=root / LOGS,
            choices={kind: _choices(kind, table, model, root) for kind, model in builtin.items()},
            mic_input=os.environ.get("PET_MIC", "" if sys.platform == "win32" else "-f avfoundation -i :default"))


def _read(path):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from e


def _choices(kind, sections, builtin, root):
    section = sections.get(kind)
    choices = [Choice("builtin", "", builtin)]
    if not section:
        return tuple(choices)
    named = {k: v for k, v in section.items() if isinstance(v, dict)}
    if named and len(named) != len(section):
        raise ConfigError(f"[{kind}]: either keys for one model or [{kind}.<name>] tables, not both")
    for id, table in (named or {"config": section}).items():
        if id == "builtin":
            raise ConfigError(f"[{kind}.builtin]: that name is the built-in model's")
        choices.append(Choice(id, table.get("label", id if named else "config.toml"),
                              _model(table, root, kind == ModelKind.ASR, f"{kind}.{id}" if named else kind)))
    return tuple(choices)


def _model(section, root, speech, what):
    allowed = {"label", "file", "url", "model", "api_key_env", "device"} | ({"projector", "api"} if speech else set())
    if unknown := set(section) - allowed:
        raise ConfigError(f"[{what}]: unknown key {sorted(unknown)}")
    if bool(section.get("file")) == bool(section.get("url")):
        raise ConfigError(f"[{what}]: give either file or url")
    device = section.get("device", "")
    if not isinstance(device, str) or device and not section.get("file"):
        raise ConfigError(f"[{what}]: device is a name in quotes, for a model file only")
    key = ""
    if name := section.get("api_key_env"):
        key = os.environ.get(name, "")
        if not key:
            raise ConfigError(f"[{what}]: environment variable {name} is not set")
    if section.get("file"):
        if speech and not section.get("projector"):
            raise ConfigError(f"[{what}]: a speech model file needs its projector")
        return Model(file=root / section["file"], projector=root / section["projector"] if speech else None,
                     device=device)
    try:
        api = AsrApi(section.get("api", AsrApi.CHAT))
    except ValueError:
        raise ConfigError(f"[{what}]: api must be one of {', '.join(AsrApi)}") from None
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
