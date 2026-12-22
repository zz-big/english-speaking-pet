import queue
import subprocess
import threading

from ..core.ports import WORDS_A_MINUTE


class Speaker:
    """Says one line at a time on a worker thread; stop() cuts the line being said and drops the ones waiting."""

    def __init__(self, rate=WORDS_A_MINUTE, mute=False):
        self.rate, self.mute = rate, mute
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        self._proc = None
        self._turn = 0
        self._hidden = False
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        while True:
            turn, text = self._queue.get()
            try:
                with self._lock:
                    if turn != self._turn:
                        continue
                    if self.mute:
                        continue
                    try:
                        self._proc = self._start(text)
                    except OSError:  # this line goes unspoken; the thread lives on for the next one
                        continue
                self._proc.wait()
            finally:
                self._queue.task_done()

    def prepare(self, visible, warm):
        self._hidden = not visible
        if not visible:
            self.stop()

    def close(self):
        self.stop()

    def _start(self, text) -> subprocess.Popen:
        raise NotImplementedError

    def say(self, text):
        if text.strip() and not self._hidden:
            self._queue.put((self._turn, text.strip()))

    def speaking(self):
        return self._queue.unfinished_tasks > 0

    def stop(self):
        with self._lock:
            self._turn += 1
            if self._proc and self._proc.poll() is None:
                self._proc.kill()
