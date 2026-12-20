"""Offline English speaking partner. The one place that picks concrete implementations and wires them up."""
import argparse
import signal
import sys

from .voice.audio import FfmpegMicrophone, SayVoice
from .llm.models import ServerModels
from .storage.store import LibraryMissing, NewerDatabase, open_records
from .cli import menu, stats
from .cli.ear import Ear
from .config import Config, ConfigError
from .voice import ear
from .sessions.factory import Sessions
from .sessions.settings import KINDS, ModelChoice
from .texts import Errors


def main():
    ap = argparse.ArgumentParser(prog="talk", description=__doc__)
    ap.add_argument("--mute", action="store_true", help=Errors.mute)
    ap.add_argument("--tech", action="store_true", help=Errors.tech)
    args = ap.parse_args()
    # Closing the terminal window must also stop the model servers: exiting runs the `with models` cleanup.
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, lambda *_: sys.exit(1))

    try:
        config = Config.from_env()
    except ConfigError as e:
        raise SystemExit(Errors.bad_config.format(problem=e)) from None
    try:
        records = open_records(config.user_db, config.content_db)
    except LibraryMissing:
        raise SystemExit(Errors.no_library) from None
    except NewerDatabase:
        raise SystemExit(Errors.newer_db) from None
    if args.tech:
        return stats.tech(Sessions(records))
    voice = SayVoice(mute=args.mute, voice=config.voice)
    models = ServerModels(config.asr, config.llm, config.logs, on_load=menu.loading)
    chosen = ModelChoice(config, records.settings, models)
    current = {kind: chosen.current(kind).model for kind in KINDS}
    if missing := [p for m in current.values() for p in chosen.missing(m)]:
        raise SystemExit(Errors.no_models.format(files="\n".join(missing)))
    models.use(**current)
    with models:
        models.start()
        menu.run(Sessions(records, models, chosen), Ear(ear.Ear(models, FfmpegMicrophone(config.mic_input))), voice)
