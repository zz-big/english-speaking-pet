"""Offline English speaking partner. The one place that picks concrete implementations and wires them up."""
import argparse
from contextlib import closing
import signal
import sys
from pathlib import Path

from .cli import menu, stats, uninstall
from .cli.ear import Ear
from .config import CUDA_SERVER, MODELS, Config, ConfigError, about
from .core.rules import ModelKind
from .installed import Installed
from .llm.download import ModelDownload
from .llm.hardware import Hardware
from .llm.models import ServerModels
from .sessions.factory import Sessions
from .sessions.settings import ModelChoice
from .storage.store import LibraryMissing, NewerDatabase, open_records
from .texts import About, Errors, Menu, Uninstall
from .voice import audio, dshow, ear
from .voice.sapi import SapiVoice, calibration_audio as windows_audio
from .voice.say import SayVoice, calibration_audio as mac_audio
from .voice.speaker import Speaker

WINDOWS = sys.platform == "win32"
TYPED = sys.platform.startswith("linux")  # the terminal only, typed: no microphone or speech


def main():
    ap = argparse.ArgumentParser(prog="taotao", description=__doc__)
    ap.add_argument("--mute", action="store_true", help=Errors.mute)
    ap.add_argument("--tech", action="store_true", help=Errors.tech)
    ap.add_argument("--app", action="store_true", help=Errors.app)
    ap.add_argument("--version", action="version", version=f"{Menu.title} {about().version}", help=About.version_help)
    ap.add_argument("--uninstall", action="store_true", help=Uninstall.help)
    ap.add_argument("--keep-records", action="store_true", help=Uninstall.keep_help)
    args = ap.parse_args()
    # Closing the terminal window must also stop the model servers: exiting runs the `with models` cleanup.
    for name in ("SIGHUP", "SIGTERM"):
        if sig := getattr(signal, name, None):
            signal.signal(sig, lambda *_: sys.exit(1))
    if WINDOWS:
        _end_children_with_us()
    if TYPED and args.app:
        raise SystemExit(Errors.typed_only)

    try:
        config = Config.from_env()
    except ConfigError as e:
        raise SystemExit(Errors.bad_config.format(problem=e)) from None
    try:
        records = open_records(config.user_db, config.content_db, config.backups)
    except LibraryMissing:
        raise SystemExit(Errors.no_library) from None
    except NewerDatabase:
        raise SystemExit(Errors.newer_db) from None
    if args.tech:
        return stats.tech(Sessions(records))
    if args.uninstall:
        return uninstall.run(Sessions(records).keeping(), Installed.here(), not args.keep_records)
    if args.app:
        from .desktop.window import Desktop  # only the app needs the window toolkit
        desktop = Desktop(Installed.here())
    hardware = Hardware(config.root / "hardware.json", CUDA_SERVER if WINDOWS else None, records.clock)
    kinds = (ModelKind.LLM,) if TYPED else tuple(ModelKind)
    models = ServerModels({kind: config.default(kind).model for kind in kinds}, config.logs,
                          on_load=desktop.loading if args.app else menu.loading, folded=args.app,
                          one_at_a_time=WINDOWS,  # a Mac has one memory for everything, and room in it
                          hardware=hardware, audio=windows_audio if WINDOWS else mac_audio,
                          auto_tune=args.app and WINDOWS,  # a Mac has only Metal to choose, far faster than its CPU
                          progress=desktop.tuning if args.app else None)
    chosen = ModelChoice(config, records.settings, models)
    current = {kind: chosen.current(kind).model for kind in kinds}
    files = ModelDownload(config.root / MODELS, {p for m in current.values() for p in (m.file, m.projector)},
                          models.start)
    fetched = {str(Path(MODELS, f.path)) for f in files.files}
    if missing := [p for m in current.values() for p in chosen.missing(m) if p not in fetched]:
        raise SystemExit(Errors.no_models.format(files="\n".join(missing)))
    for kind, model in current.items():
        models.use(kind, model)
    voice = Speaker(mute=True) if TYPED else SapiVoice(mute=args.mute) if WINDOWS else \
        SayVoice(mute=args.mute)
    with models, closing(voice):
        if not files.missing():
            models.start()
        sessions = Sessions(records, models, chosen, hears=not TYPED, files=files, about=about(),
                            acceleration=models if args.app else None)
        mic = audio.FfmpegMicrophone(config.mic_input, *([dshow.microphone] if WINDOWS else []))
        listener = None if TYPED else ear.Ear(models, mic)
        if args.app:
            desktop.run(sessions, listener, voice, models.close, models.demand)
        else:
            menu.run(sessions, Ear(listener) if listener else None, voice)


def _end_children_with_us():
    """Windows has no hang-up signal, and closing the console ends the app before `with models` can stop the model
    servers. So the app joins a job that ends every process in it once its last handle closes, which is when the app
    ends however it ends; the processes it starts join the job with it."""
    import ctypes
    from ctypes import wintypes

    class Basic(ctypes.Structure):
        _fields_ = [("per_process_time", ctypes.c_int64), ("per_job_time", ctypes.c_int64),
                    ("flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
                    ("max_working_set", ctypes.c_size_t), ("processes", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("process_memory", ctypes.c_size_t),
                    ("job_memory", ctypes.c_size_t), ("peak_process_memory", ctypes.c_size_t),
                    ("peak_job_memory", ctypes.c_size_t)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    limits = Extended()
    limits.basic.flags = 0x2800  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, and _BREAKAWAY_OK for the uninstaller
    job = kernel.CreateJobObjectW(None, None)
    # Left open on purpose: the handle closes when the app's process ends. Failing here only loses the cleanup.
    if job and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())
