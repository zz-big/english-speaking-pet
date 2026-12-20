from concurrent.futures import Future, ThreadPoolExecutor


class Background:
    """Model work done while the learner reads, thinks or talks. One job at a time: the foreground keeps the other
    model slot."""

    def __init__(self):
        self._pool = ThreadPoolExecutor(1)

    def submit(self, fn, *args) -> Future:
        return self._pool.submit(fn, *args)

    def close(self, wait=True):
        """Without waiting, jobs not yet started are dropped."""
        self._pool.shutdown(wait=wait, cancel_futures=not wait)


class Inline(Background):
    """Each job runs as it is submitted, so a test sees one order of events and never waits on a thread."""

    def __init__(self):
        pass

    def submit(self, fn, *args) -> Future:
        done = Future()
        try:
            done.set_result(fn(*args))
        except Exception as e:  # kept for result(), as a thread would
            done.set_exception(e)
        return done

    def close(self, wait=True):
        pass
