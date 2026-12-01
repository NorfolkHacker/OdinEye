import subprocess
import sys
import threading
import time
from concurrent.futures import Future

from runar_ui.app import shutdown_workers
from runar_ui.worker import DaemonExecutor


def test_runs_jobs_in_order_on_a_daemon_thread():
    ex = DaemonExecutor("t")
    seen = []
    f1 = ex.submit(lambda: seen.append(threading.current_thread()) or 1)
    f2 = ex.submit(lambda x: x * 2, 21)
    assert f1.result(timeout=1) == 1 and f2.result(timeout=1) == 42
    assert seen[0].daemon is True
    ex.shutdown(wait=True)


def test_exception_lands_in_future():
    ex = DaemonExecutor("t")
    f = ex.submit(lambda: 1 / 0)
    assert isinstance(f.exception(timeout=1), ZeroDivisionError)
    ex.shutdown(wait=True)


def test_shutdown_cancels_queued_and_does_not_wait():
    ex = DaemonExecutor("t")
    gate = threading.Event()
    running = ex.submit(gate.wait, 5)
    queued = ex.submit(lambda: "never")
    t0 = time.monotonic()
    ex.shutdown(wait=False, cancel_futures=True)
    assert time.monotonic() - t0 < 0.2
    assert queued.cancelled()
    gate.set()
    assert running.result(timeout=1) is True


def test_interpreter_exits_with_a_job_still_running():
    code = (
        "import time\n"
        "from runar_ui.worker import DaemonExecutor\n"
        "ex = DaemonExecutor('t')\n"
        "ex.submit(time.sleep, 30)\n"
        "time.sleep(0.1)\n"
        "ex.shutdown(wait=False, cancel_futures=True)\n"
    )
    t0 = time.monotonic()
    subprocess.run([sys.executable, "-c", code], check=True, timeout=10)
    assert time.monotonic() - t0 < 5


class Ex:
    def __init__(self):
        self.shutdowns = []

    def shutdown(self, wait=True, cancel_futures=False):
        self.shutdowns.append((wait, cancel_futures))


def test_shutdown_workers_lets_a_running_stop_finish():
    action, stop = Ex(), Ex()
    f = Future()
    threading.Timer(0.2, f.set_result, args=([],)).start()
    t0 = time.monotonic()
    shutdown_workers(action, stop, [f], grace=3.0)
    assert f.done() and time.monotonic() - t0 < 2.0
    assert action.shutdowns == [(False, True)]
    assert stop.shutdowns == [(False, False)]


def test_shutdown_workers_wait_is_bounded():
    action, stop = Ex(), Ex()
    f = Future()  # never finishes
    t0 = time.monotonic()
    shutdown_workers(action, stop, [f], grace=0.3)
    assert 0.25 < time.monotonic() - t0 < 1.5


def test_shutdown_workers_tolerates_an_already_shut_down_action_executor():
    action, stop = DaemonExecutor("t-a"), DaemonExecutor("t-s")
    action.shutdown(wait=False, cancel_futures=True)
    shutdown_workers(action, stop, [], grace=0.1)  # no error
