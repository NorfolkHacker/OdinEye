"""One background thread per backend: fetch every `interval` seconds and keep
the latest Snapshot. Never raises; failures keep the previous good data."""
import threading
import time

from .snapshot import EMPTY, FetchError, Snapshot


class Poller:
    def __init__(self, fetch, interval: float, clock=time.monotonic, name: str = "poller"):
        self._fetch = fetch
        self._interval = interval
        self._clock = clock
        self._name = name
        self._lock = threading.Lock()
        self._snap = EMPTY
        self._stop = threading.Event()
        self._thread = None

    def latest(self) -> Snapshot:
        with self._lock:
            return self._snap

    def poll_once(self) -> Snapshot:
        prev = self.latest()
        try:
            data = self._fetch()
            snap = Snapshot(ok=True, data=data, error=None, fetched_at=self._clock())
        except FetchError as e:
            snap = Snapshot(ok=False, data=prev.data, error=str(e), fetched_at=prev.fetched_at)
        except Exception as e:  # noqa: BLE001 - a poller must never die
            snap = Snapshot(ok=False, data=prev.data, error=f"{type(e).__name__}: {e}", fetched_at=prev.fetched_at)
        with self._lock:
            self._snap = snap
        return snap

    def _loop(self):
        while not self._stop.is_set():
            self.poll_once()
            self._stop.wait(self._interval)

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name=self._name, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
