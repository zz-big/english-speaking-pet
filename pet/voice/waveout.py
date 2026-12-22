import ctypes as c
from collections import deque

RATE = 22050
DONE = 1  # WHDR_DONE


class Format(c.Structure):
    _pack_ = 1
    _fields_ = [("tag", c.c_ushort), ("channels", c.c_ushort), ("rate", c.c_uint), ("bytes_per_sec", c.c_uint),
                ("align", c.c_ushort), ("bits", c.c_ushort), ("extra", c.c_ushort)]


class Header(c.Structure):
    _fields_ = [("data", c.c_char_p), ("size", c.c_uint), ("recorded", c.c_uint), ("user", c.c_size_t),
                ("flags", c.c_uint), ("loops", c.c_uint), ("next", c.c_void_p), ("reserved", c.c_size_t)]


class WaveOut:
    def __init__(self):
        self.api = c.windll.winmm
        self.handle = c.c_void_p()
        self.buffers = deque()
        fmt = Format(1, 1, RATE, RATE * 2, 2, 16, 0)
        if self.api.waveOutOpen(c.byref(self.handle), -1, c.byref(fmt), 0, 0, 0):
            raise OSError("waveOutOpen failed")

    def _release(self):
        while self.buffers and self.buffers[0].flags & DONE:
            header = self.buffers[0]
            if self.api.waveOutUnprepareHeader(self.handle, c.byref(header), c.sizeof(header)):
                break
            self.buffers.popleft()

    def write(self, pcm):
        self._release()
        header = Header(pcm, len(pcm))
        if self.api.waveOutPrepareHeader(self.handle, c.byref(header), c.sizeof(header)):
            raise OSError("waveOutPrepareHeader failed")
        if self.api.waveOutWrite(self.handle, c.byref(header), c.sizeof(header)):
            self.api.waveOutUnprepareHeader(self.handle, c.byref(header), c.sizeof(header))
            raise OSError("waveOutWrite failed")
        # Windows holds the pointer until playback finishes. The header keeps the PCM bytes alive.
        self.buffers.append(header)

    def playing(self):
        self._release()
        return bool(self.buffers)

    def stop(self):
        if self.playing():
            self.api.waveOutReset(self.handle)
            self._release()

    def close(self):
        self.stop()
        self.api.waveOutClose(self.handle)
