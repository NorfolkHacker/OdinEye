import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait

from fakes import SyncExecutor

from runar_ui.actions import Actions
from runar_ui.app import MENU_DASHBOARD, MENU_QUIT, MENU_RESTART_PWN, MENU_RESUME, App
from runar_ui.config import load
from runar_ui.dev import samples
from runar_ui.intents import Intent
from runar_ui.ragnar import parse_status
from runar_ui.scope import Scope
from runar_ui.snapshot import EMPTY, ActionResult, PwnState, Snapshot


class FakePoller:
    def __init__(self, snap=EMPTY):
        self.snap = snap

    def latest(self):
        return self.snap


class Rec:
    def __init__(self):
        self.calls = []
        self.want_screen = False

    def __getattr__(self, name):
        def m():
            self.calls.append(name)
            return ActionResult(True, f"{name} ok")
        return m


class FakeInhibitor:
    def __init__(self):
        self.values = []

    def set(self, v):
        self.values.append(v)


def make(now=100.0, automation=True, recon=True, rag=None, pwn=None, executor=None, stop_executor=None):
    rag, pwn = rag or Rec(), pwn or Rec()
    rstate = parse_status({**samples.RAGNAR_STATUS, "automation_enabled": automation})
    pstate = PwnState(b"F", 3, recon, 4, "x.pcap", 5.0, ("x.pcap",), ())
    rp = FakePoller(Snapshot(True, rstate, None, now))
    pp = FakePoller(Snapshot(True, pstate, None, now))
    opened = []
    sp = FakePoller(Snapshot(True, Scope(True, "HomeLab", ("192.168.1.50",), "HomeLab", "in scope: HomeLab"), None, now))
    app = App(load({}), rag, rp, pp, Actions(rag, pwn), FakeInhibitor(),
              executor or SyncExecutor(), stop_executor or SyncExecutor(),
              open_url=lambda u: opened.append(u) or True, battery_fn=lambda: 81, scope_poller=sp)
    return app, rag, pwn, rp, pp, opened


def test_a_pauses_running_ragnar_and_toasts():
    app, rag, pwn, *_ = make()
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    app.update(100.0)
    assert rag.calls == ["pause"]
    assert [m for m, ok, _ in app.toasts] == ["pause ok"]
    app.update(104.0)  # toast expires after 3 s
    assert app.toasts == []


def test_b_and_y():
    app, rag, pwn, *_ = make(recon=False)
    app.handle(Intent.TOGGLE_PWN, 100.0)
    app.handle(Intent.SCAN, 100.0)
    assert pwn.calls == ["recon_on"] and rag.calls == ["scan"]


def test_views_cycle_and_raw_wants_screen():
    app, rag, *_ = make()
    assert app.view == "split"
    for _ in range(4):
        app.handle(Intent.NEXT_VIEW, 100.0)
    assert app.view == "raw"
    app.update(100.0)
    assert rag.want_screen is True
    app.handle(Intent.NEXT_VIEW, 100.0)
    assert app.view == "split"
    app.handle(Intent.PREV_VIEW, 100.0)
    assert app.view == "raw"


def test_emergency_stop_then_resume_from_menu():
    app, rag, pwn, *_ = make()
    app.handle(Intent.MENU, 100.0)
    app.handle(Intent.EMERGENCY_STOP, 100.0)  # works even with the menu open
    assert app.menu_open is False
    assert app.actions.stopped
    # stop steps, then the sweep re-applies pause + recon off on the action queue
    assert rag.calls == ["pause", "pause"] and pwn.calls == ["recon_off", "stop_service", "recon_off"]
    vm = app.view_model(100.0)
    assert vm.stopped and len(vm.stop_report) == 3
    app.update(100.0)  # the poll still shows Ragnar running: the stopped guard pauses it, quietly
    assert app.toasts == []  # e-stop results live in the banner, not in toasts
    assert rag.calls == ["pause", "pause", "pause"]
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)  # blocked
    assert rag.calls == ["pause", "pause", "pause"]
    app.handle(Intent.MENU, 100.0)
    assert app.menu_items()[0] == MENU_RESUME
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)  # A = select "Resume all"
    assert pwn.calls[-1] == "start_service" and rag.calls[-1] == "resume"
    assert not app.actions.stopped and app.menu_open is False


def test_menu_navigation_dashboard_and_quit():
    app, rag, pwn, rp, pp, opened = make()
    assert app.menu_items() == [MENU_DASHBOARD, MENU_RESTART_PWN, MENU_QUIT]
    app.handle(Intent.MENU, 100.0)
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert opened == ["http://127.0.0.1:8000"]
    app.handle(Intent.MENU, 100.0)
    app.handle(Intent.DOWN, 100.0)
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert pwn.calls == ["restart_service"]
    app.handle(Intent.MENU, 100.0)
    app.handle(Intent.UP, 100.0)  # wraps to Quit
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert app.running is False


def test_menu_back_closes():
    app, *_ = make()
    app.handle(Intent.MENU, 100.0)
    app.handle(Intent.TOGGLE_PWN, 100.0)
    assert app.menu_open is False


def test_inhibitor_follows_activity():
    app, rag, pwn, rp, pp, _ = make(automation=True, recon=False)
    app.update(100.0)
    assert app.inhibitor.values[-1] is True
    app2, *_ = make(automation=False, recon=False)
    app2.update(100.0)
    assert app2.inhibitor.values[-1] is False
    app3, *_ = make(automation=True, recon=True)
    app3.update(200.0)  # both snapshots 100 s old -> OFFLINE
    assert app3.inhibitor.values[-1] is False


def test_view_model_fields():
    app, *_ = make()
    app.update(100.0)
    vm = app.view_model(101.0, clock_text="14:32")
    assert vm.view == "split" and vm.battery == 81 and vm.clock_text == "14:32"
    assert vm.ragnar.level == 7 and vm.pwn.ap_count == 3
    assert vm.anim.value == "scan" and vm.ragnar_age == 1.0


def test_quit_intent():
    app, *_ = make()
    app.handle(Intent.QUIT, 100.0)
    assert app.running is False


class SlowRestart(Rec):
    def __init__(self):
        super().__init__()
        self.restarting = threading.Event()

    def restart_service(self):
        self.restarting.set()
        time.sleep(1.0)
        self.calls.append("restart_service")
        return ActionResult(True, "restart ok")


def test_emergency_stop_latches_at_once_while_action_worker_is_busy():
    action_ex = ThreadPoolExecutor(max_workers=1)
    stop_ex = ThreadPoolExecutor(max_workers=1)
    try:
        app, rag, pwn, *_ = make(pwn=SlowRestart(), executor=action_ex, stop_executor=stop_ex)
        app.handle(Intent.MENU, 100.0)
        app.handle(Intent.DOWN, 100.0)
        app.handle(Intent.TOGGLE_RAGNAR, 100.0)  # Restart pwnagotchi: worker busy for 1 s
        assert pwn.restarting.wait(1.0)
        t0 = time.monotonic()
        app.handle(Intent.EMERGENCY_STOP, 100.0)
        assert app.actions.stopped is True
        assert time.monotonic() - t0 < 0.2
        assert "restart_service" not in pwn.calls  # the restart is still running
        done, _ = wait(app.stop_futures, timeout=0.8)
        assert len(done) == len(app.stop_futures) == 1  # stop did not queue behind the restart
        assert [lbl for lbl, _ in app.actions.report()] == [
            "Ragnar orchestrator stop", "bettercap wifi.recon off", "stop pwnagotchi.service"]
    finally:
        action_ex.shutdown(wait=True)
        stop_ex.shutdown(wait=True)
    # the sweep ran after the restart on the action queue
    assert pwn.calls[-2:] == ["restart_service", "recon_off"]


def test_menu_closes_when_latch_flips_and_a_does_not_resume():
    app, rag, pwn, *_ = make()
    app.handle(Intent.MENU, 100.0)
    vm = app.view_model(100.0)
    assert vm.menu_items == [MENU_DASHBOARD, MENU_RESTART_PWN, MENU_QUIT]
    app.actions.latch()  # stop lands from elsewhere while the menu is open
    app.update(100.0)
    assert app.menu_open is False
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)  # A: menu is gone, and A is blocked
    assert "resume" not in rag.calls and "start_service" not in pwn.calls
    assert app.actions.stopped is True


def test_menu_latch_flip_before_any_frame_is_caught_by_handle():
    app, rag, pwn, rp, pp, opened = make()
    app.actions.latch()
    app.handle(Intent.MENU, 100.0)
    assert app.view_model(100.0).menu_items[0] == MENU_RESUME
    app.actions.stopped = False  # latch cleared (e.g. resume finished) with no frame in between
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)  # would have been "Resume all"
    assert app.menu_open is False
    assert "resume" not in rag.calls and "start_service" not in pwn.calls
    assert opened == []  # items did not shift: "Open Ragnar dashboard" was not chosen either

