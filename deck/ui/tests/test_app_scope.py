from concurrent.futures import Future

from fakes import FakeHttp, FakeResp, SyncExecutor
from test_app import FakeInhibitor, FakePoller, Rec

from runar_ui.actions import LEFT_SCOPE_MSG, STOP_RUNNING_MSG, Actions
from runar_ui.app import MENU_RESUME, SCOPE_NOT_RUNNING, App, quit_pause
from runar_ui.config import load
from runar_ui.dev import samples
from runar_ui.estop import EstopFlag
from runar_ui.intents import Intent
from runar_ui.ragnar import RagnarClient, parse_status
from runar_ui.scope import Scope
from runar_ui.snapshot import PwnState, Snapshot

OUT_REASON = "10.0.0.5 not in 192.168.1.0/24"


def scope_snap(in_scope, at=100.0):
    sc = Scope(in_scope, "HomeLab", ("192.168.1.50",) if in_scope else ("10.0.0.5",),
               "HomeLab" if in_scope else None, "in scope: HomeLab" if in_scope else OUT_REASON)
    return Snapshot(True, sc, None, at)


def ragnar_snap(automation, at=100.0):
    return Snapshot(True, parse_status({**samples.RAGNAR_STATUS, "automation_enabled": automation}), None, at)


class NeverExecutor:
    """A stop executor whose work never finishes (a long systemctl stop)."""

    def submit(self, fn, *args):
        return Future()


def mk(automation=False, in_scope=True, flag=None, scope_poller="default", stop_executor=None):
    rag, pwn = Rec(), Rec()
    rp = FakePoller(ragnar_snap(automation))
    pp = FakePoller(Snapshot(True, PwnState(b"F", 3, True, 4, "x.pcap", 5.0, ("x.pcap",), ()), None, 100.0))
    sp = FakePoller(scope_snap(in_scope)) if scope_poller == "default" else scope_poller
    actions = Actions(rag, pwn, flag)
    app = App(load({}), rag, rp, pp, actions, FakeInhibitor(), SyncExecutor(),
              stop_executor or SyncExecutor(), open_url=lambda u: True, battery_fn=lambda: 81,
              scope_poller=sp)
    return app, rag, pwn, rp, sp


def toasts(app):
    return [m for m, ok, _ in app.toasts]


def test_resume_blocked_out_of_scope():
    app, rag, *_ = mk(automation=False, in_scope=False)
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert rag.calls == []
    assert toasts(app) == [f"Out of scope: {OUT_REASON}"]


def test_resume_allowed_in_scope():
    app, rag, *_ = mk(automation=False, in_scope=True)
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert rag.calls == ["resume"]


def test_pause_always_allowed_out_of_scope():
    app, rag, *_ = mk(automation=True, in_scope=False)
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert rag.calls == ["pause"]


def test_no_or_stale_scope_poller_is_out_of_scope():
    app, rag, *_ = mk(scope_poller=None)
    assert app.scope(100.0).reason == SCOPE_NOT_RUNNING and not app.scope(100.0).in_scope
    app, rag, *_ = mk(scope_poller=FakePoller(scope_snap(True, at=80.0)))
    assert not app.scope(100.0).in_scope  # 20 s old: offline
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert rag.calls == []


def test_scope_guard_pauses_once_and_rearms():
    app, rag, pwn, rp, sp = mk(automation=True, in_scope=False)
    app.update(100.0)
    assert rag.calls == ["pause"]
    rp.snap = ragnar_snap(True, at=101.0)
    sp.snap = scope_snap(False, at=101.0)
    app.update(101.0)  # the pause's toast is harvested on the next frame
    assert rag.calls == ["pause"]  # no repeat while the pause takes effect
    assert LEFT_SCOPE_MSG in toasts(app)
    rp.snap = ragnar_snap(True, at=115.5)
    sp.snap = scope_snap(False, at=115.5)
    app.update(115.5)
    assert rag.calls == ["pause", "pause"]  # retry after 15 s: still running
    rp.snap = ragnar_snap(False, at=116.0)
    app.update(116.0)  # seen paused: re-armed
    rp.snap = ragnar_snap(True, at=117.0)  # started again from the dashboard
    sp.snap = scope_snap(False, at=117.0)
    app.update(117.0)
    assert rag.calls == ["pause", "pause", "pause"]


def test_scope_guard_quiet_in_scope():
    app, rag, *_ = mk(automation=True, in_scope=True)
    app.update(100.0)
    assert rag.calls == []
    assert app.ragnar_seen_running is True


def test_resume_all_out_of_scope_keeps_ragnar_paused():
    app, rag, pwn, *_ = mk(automation=False, in_scope=False)
    app.handle(Intent.EMERGENCY_STOP, 100.0)
    app.handle(Intent.MENU, 100.0)
    assert app.menu_items()[0] == MENU_RESUME
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    app.update(100.0)
    assert "resume" not in rag.calls and "start_service" in pwn.calls
    assert f"Ragnar stays paused: {OUT_REASON}" in toasts(app)
    assert not app.actions.stopped


def test_resume_all_refused_while_stop_running():
    app, rag, pwn, *_ = mk(stop_executor=NeverExecutor())
    app.handle(Intent.EMERGENCY_STOP, 100.0)
    assert app.stop_running()
    app.handle(Intent.MENU, 100.0)
    assert app.view_model(100.0).menu_disabled == [MENU_RESUME]
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert STOP_RUNNING_MSG in toasts(app)
    assert "start_service" not in pwn.calls and app.actions.stopped


def test_view_model_carries_scope_and_restored_stop(tmp_path):
    f = EstopFlag(str(tmp_path / "estop"))
    f.write()
    app, *_ = mk(flag=f)
    assert app.actions.restore()
    vm = app.view_model(100.0)
    assert vm.scope.in_scope and vm.stopped and vm.stop_since == f.since() and vm.menu_disabled == []


def test_quit_pause_only_if_ragnar_was_seen_running():
    app, rag, *_ = mk(automation=False)
    app.update(100.0)
    assert quit_pause(app) is None and rag.calls == []
    app, rag, *_ = mk(automation=True, in_scope=True)
    app.update(100.0)
    quit_pause(app)
    assert rag.calls == ["pause_quick"]


def test_pause_quick_uses_short_timeout():
    b = "http://127.0.0.1:8000"
    http = FakeHttp().on("POST", b + "/api/automation/orchestrator/stop", FakeResp(200, {"success": True}))
    r = RagnarClient(load({}), http=http).pause_quick()
    assert r.ok and http.calls[-1][2]["timeout"] == (2.0, 3.0)
