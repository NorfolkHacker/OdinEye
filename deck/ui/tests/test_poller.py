import threading
import time

from runar_ui.poller import Poller
from runar_ui.snapshot import EMPTY, FetchError


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_initial_is_empty():
    assert Poller(lambda: 1, 1.0).latest() is EMPTY


def test_success_then_failure_keeps_data():
    clock = Clock()
    results = iter([lambda: "A", lambda: (_ for _ in ()).throw(FetchError("Ragnar unreachable (:8000)"))])
    p = Poller(lambda: next(results)(), 1.0, clock=clock)
    s = p.poll_once()
    assert s.ok and s.data == "A" and s.fetched_at == 100.0 and s.error is None
    clock.t = 103.0
    s = p.poll_once()
    assert not s.ok and s.data == "A" and s.fetched_at == 100.0
    assert s.error == "Ragnar unreachable (:8000)"
    assert p.latest() is s


def test_unexpected_exception_is_captured():
    def boom():
        raise KeyError("x")
    s = Poller(boom, 1.0).poll_once()
    assert not s.ok and s.error.startswith("KeyError")


def test_thread_polls_and_stops():
    hit = threading.Event()
    calls = []

    def fetch():
        calls.append(1)
        hit.set()
        return len(calls)

    p = Poller(fetch, 0.01, name="t")
    p.start()
    assert hit.wait(2.0)
    p.stop()
    assert not p._thread.is_alive()
    n = len(calls)
    time.sleep(0.05)
    assert len(calls) == n
    assert n >= 1 and p.latest().ok
