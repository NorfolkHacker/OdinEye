from runar_ui.actions import BLOCKED_MSG, Actions
from runar_ui.snapshot import ActionResult


class Rec:
    """Records calls; per-method results/exceptions via `results`."""

    def __init__(self, **results):
        self.calls = []
        self.results = results

    def __getattr__(self, name):
        def m():
            self.calls.append(name)
            r = self.results.get(name, ActionResult(True, f"{name} ok"))
            if isinstance(r, Exception):
                raise r
            return r
        return m


def test_toggle_ragnar_pauses_or_resumes():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    assert a.toggle_ragnar(True)[0].message == "pause ok"
    assert a.toggle_ragnar(False)[0].message == "resume ok"
    assert rag.calls == ["pause", "resume"]


def test_toggle_pwn():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    a.toggle_pwn(True)
    a.toggle_pwn(False)
    assert pwn.calls == ["recon_off", "recon_on"]
    r = a.toggle_pwn(None)
    assert r == [ActionResult(False, "Pwnagotchi not running")]
    assert pwn.calls == ["recon_off", "recon_on"]


def test_emergency_stop_runs_every_step_even_when_some_fail():
    rag = Rec(pause=RuntimeError("boom"))
    pwn = Rec(recon_off=ActionResult(False, "Pwn recon off: bettercap unreachable"))
    a = Actions(rag, pwn)
    a.emergency_stop()
    assert a.stopped is True
    assert rag.calls == ["pause"]
    assert pwn.calls == ["recon_off", "stop_service"]
    labels = [lbl for lbl, _ in a.stop_report]
    assert labels == ["Ragnar orchestrator stop", "bettercap wifi.recon off", "stop pwnagotchi.service"]
    oks = [r.ok for _, r in a.stop_report]
    assert oks == [False, False, True]
    assert a.stop_report[0][1].message == "RuntimeError: boom"


def test_stopped_blocks_toggles_scan_and_restart():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    a.emergency_stop()
    rag.calls.clear()
    pwn.calls.clear()
    for r in (a.toggle_ragnar(False), a.toggle_pwn(False), a.scan(), a.restart_pwn()):
        assert r == [ActionResult(False, BLOCKED_MSG)]
    assert rag.calls == [] and pwn.calls == []


def test_resume_all_starts_service_then_ragnar_and_clears_latch():
    rag, pwn = Rec(), Rec(start_service=ActionResult(False, "systemctl start: not permitted: install polkit rule"))
    a = Actions(rag, pwn)
    assert a.resume_all() == []  # not stopped: nothing to do
    a.emergency_stop()
    rag.calls.clear()
    pwn.calls.clear()
    res = a.resume_all()
    assert pwn.calls == ["start_service"] and rag.calls == ["resume"]
    assert [r.ok for r in res] == [False, True]
    assert a.stopped is False and a.stop_report == []


def test_scan_and_restart_when_running():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    a.scan()
    a.restart_pwn()
    assert rag.calls == ["scan"] and pwn.calls == ["restart_service"]


def test_latch_is_synchronous_and_bumps_epoch():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    assert a.epoch == 0
    assert a.latch() == 1
    assert a.stopped is True and a.stop_report == []
    assert rag.calls == [] and pwn.calls == []  # latch itself never blocks on a backend
    assert a.latch() == 2


def test_run_stop_steps_fills_report_without_clearing_it():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    e = a.latch()
    res = a.run_stop_steps(e)
    assert [r.ok for r in res] == [True, True, True]
    assert len(a.report()) == 3
    assert a.report() is not a.stop_report  # a copy taken under the lock


def test_stale_stop_run_does_not_write_into_newer_report():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    old = a.latch()
    a.latch()
    a.run_stop_steps(old)  # still runs every step ...
    assert rag.calls == ["pause"] and pwn.calls == ["recon_off", "stop_service"]
    assert a.report() == []  # ... but the newer stop owns the banner


class LatchOnStart(Rec):
    """start_service lands an emergency stop mid-resume (as the main thread would)."""

    def __init__(self):
        super().__init__()
        self.actions = None

    def start_service(self):
        self.calls.append("start_service")
        self.actions.latch()
        return ActionResult(True, "start ok")


def test_resume_all_aborted_by_stop_mid_resume():
    rag, pwn = Rec(), LatchOnStart()
    a = Actions(rag, pwn)
    pwn.actions = a
    a.emergency_stop()
    rag.calls.clear()
    res = a.resume_all()
    assert "resume" not in rag.calls
    assert a.stopped is True
    assert res[-1].ok is False and "emergency stop" in res[-1].message


def test_sweep_reapplies_stop_only_while_that_stop_is_latched():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    assert a.sweep(0) == []  # never stopped
    e = a.latch()
    a.sweep(e)
    assert rag.calls == ["pause"] and pwn.calls == ["recon_off"]
    a.run_stop_steps(e)
    a.resume_all()
    assert not a.stopped
    rag.calls.clear()
    pwn.calls.clear()
    assert a.sweep(e) == []  # resumed since: do nothing
    assert rag.calls == [] and pwn.calls == []
