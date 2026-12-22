import re
import subprocess

from ..core.ports import MicrophoneError
from ..core.process import DETACHED

BUFFER = "50"  # milliseconds; left to the device, often 500: that much later to start


def microphone():
    """ffmpeg's arguments for the first DirectShow microphone: Windows has no default device to name."""
    return ["-f", "dshow", "-audio_buffer_size", BUFFER, "-i", f"audio={first_microphone()}"]


def first_microphone():
    try:
        listed = subprocess.run(["ffmpeg", "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
                                capture_output=True, timeout=15, **DETACHED)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise MicrophoneError(f"ffmpeg: {e}") from e
    if not (names := microphones(listed.stderr.decode(errors="replace"))):
        raise MicrophoneError("ffmpeg lists no DirectShow microphone")
    return names[0]


AUDIO = re.compile(r'"([^"]+)"\s*\(audio\)')
NAME = re.compile(r'\]\s+"([^"]+)"')


def microphones(listing):
    """The audio devices in what `ffmpeg -list_devices true -f dshow` writes."""
    if names := AUDIO.findall(listing):
        return names
    # Before ffmpeg 5 each device was not marked; audio devices followed a heading of their own.
    _, _, audio = listing.partition("DirectShow audio devices")
    return [m.group(1) for line in audio.splitlines() if "Alternative name" not in line
            and (m := NAME.search(line))]
