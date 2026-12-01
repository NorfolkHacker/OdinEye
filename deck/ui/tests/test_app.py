from fakes import SyncExecutor

from runar_ui.actions import Actions
from runar_ui.app import MENU_DASHBOARD, MENU_QUIT, MENU_RESTART_PWN, MENU_RESUME, App
from runar_ui.config import load
from runar_ui.dev import samples
from runar_ui.intents import Intent
from runar_ui.ragnar import parse_status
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


def make(now=100.0, automation=True, recon=True):
    rag, pwn = Rec(), Rec()
    rstate = parse_status({**samples.RAGNAR_STATUS, "automation_enabled": automation})
    pstate = PwnState(b"F", 3, recon, 4, "x.pcap", 5.0, ("x.pcap",), ())
    rp = FakePoller(Snapshot(True, rstate, None, now))
    pp = FakePoller(Snapshot(True, pstate, None, now))
    opened = []
    app = App(load({}), rag, rp, pp, Actions(rag, pwn), FakeInhibitor(), SyncExecutor(),
              open_url=lambda u: opened.append(u) or True, battery_fn=lambda: 81)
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
    assert rag.calls == ["pause"] and pwn.calls == ["recon_off", "stop_service"]
    vm = app.view_model(100.0)
    assert vm.stopped and len(vm.stop_report) == 3
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)  # blocked
    assert rag.calls == ["pause"]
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
