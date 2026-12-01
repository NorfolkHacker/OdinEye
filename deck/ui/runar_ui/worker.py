"""A one-thread executor whose worker is a daemon thread.

ThreadPoolExecutor joins its workers at interpreter exit even after
shutdown(wait=False), so one slow backend call (systemctl has a 30 s
timeout) would hold the process open after the window closed. This worker
never blocks exit; App decides how long a running emergency stop may finish."""
import queue
import threading
from concurrent.futures import Future


class DaemonExecutor:
    def __init__(self, name: str):
        self._q = queue.SimpleQueue()
        self._lock = threading.Lock()
        self._closed = False
        self._thread = threading.Thread(target=self._loop, name=name, daemon=True)
        self._thread.start()

    def submit(self, fn, *args) -> Future:
        f = Future()
        with self._lock:
            if self._closed:
                raise RuntimeError("cannot submit after shutdown")
            self._q.put((f, fn, args))
        return f

    def _loop(self):
        while True:
            item = self._q.get()
            if item is None:
                return
            f, fn, args = item
            if not f.set_running_or_notify_cancel():
                continue
            try:
                f.set_result(fn(*args))
            except BaseException as e:  # noqa: BLE001 - hand it to the caller
                f.set_exception(e)

    def shutdown(self, wait=True, cancel_futures=False):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if cancel_futures:
                while True:
                    try:
                        item = self._q.get_nowait()
                    except queue.Empty:
                        break
                    if item is not None:
                        item[0].cancel()
            self._q.put(None)
        if wait:
            self._thread.join()
