from test_actions import Rec

from runar_ui.actions import LEFT_SCOPE_MSG, STOP_RUNNING_MSG, Actions
from runar_ui.estop import EstopFlag
from runar_ui.snapshot import ActionResult


class PwnSpy(Rec):
    """Records whether the stop flag still existed when start_service ran."""

    def __init__(self, flag):
        super().__init__()
        self.flag = flag
        self.flag_at_start = None

    def start_service(self):
        self.calls.append("start_service")
        self.flag_at_start = self.flag.exists()
        return ActionResult(True, "started")


def test_latch_writes_flag_and_resume_clears_it_before_start(tmp_path):
    f = EstopFlag(str(tmp_path / "estop"))
    rag, pwn = Rec(), PwnSpy(f)
    a = Actions(rag, pwn, f)
    a.emergency_stop()
    assert f.exists() and a.stopped and a.stops_running == 0
    a.resume_all()
    assert pwn.flag_at_start is False
    assert not f.exists() and not a.stopped and rag.calls == ["pause", "resume"]


def test_flag_write_failure_shows_in_report_and_stop_still_runs(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn, EstopFlag(str(blocker / "sub" / "estop")))
    a.emergency_stop()
    rep = a.report()
    assert rep[0][0] == "persist stop flag" and not rep[0][1].ok
    assert [lbl for lbl, _ in rep[1:]] == ["Ragnar orchestrator stop", "bettercap wifi.recon off",
                                           "stop pwnagotchi.service"]
    assert rag.calls == ["pause"] and pwn.calls == ["recon_off", "stop_service"]


def test_flag_clear_failure_keeps_the_latch(tmp_path):
    d = tmp_path / "estop"
    d.mkdir()
    (d / "x").write_text("y")
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn, EstopFlag(str(d)))
    a.emergency_stop()
    res = a.resume_all()
    assert len(res) == 1 and not res[0].ok and res[0].message.startswith("Could not clear stop flag: ")
    assert a.stopped and "start_service" not in pwn.calls


def test_resume_refused_while_stop_steps_still_running():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    epoch = a.latch()  # steps not run yet
    assert a.stops_running == 1
    assert a.resume_all() == [ActionResult(False, STOP_RUNNING_MSG)]
    a.run_stop_steps(epoch)
    assert a.stops_running == 0
    a.resume_all()
    assert not a.stopped


def test_resume_out_of_scope_keeps_ragnar_paused():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    a.emergency_stop()
    res = a.resume_all(False, "10.0.0.5 not in 192.168.1.0/24")
    assert rag.calls == ["pause"]  # only the stop's pause; no resume
    assert "start_service" in pwn.calls
    assert res[-1] == ActionResult(False, "Ragnar stays paused: 10.0.0.5 not in 192.168.1.0/24")
    assert not a.stopped


def test_restore_from_flag_returns_an_epoch_with_steps_pending(tmp_path):
    f = EstopFlag(str(tmp_path / "estop"))
    f.write()
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn, f)
    epoch = a.restore()
    assert epoch == a.epoch == 1
    assert a.stopped and a.since and a.report() == [] and a.stops_running == 1
    assert a.resume_all() == [ActionResult(False, STOP_RUNNING_MSG)]  # steps not re-applied yet
    a.run_stop_steps(epoch, False)
    assert rag.calls == ["pause"] and pwn.calls == ["recon_off", "stop_service"]
    assert a.report() == [] and a.stops_running == 0  # banner keeps STILL ACTIVE (since ...)
    a.resume_all()
    assert not a.stopped and a.since is None and not f.exists()


def test_restore_without_flag(tmp_path):
    a = Actions(Rec(), Rec(), EstopFlag(str(tmp_path / "estop")))
    assert a.restore() is None and not a.stopped and a.stops_running == 0
    assert Actions(Rec(), Rec()).restore() is None


def test_run_stop_steps_report_flag():
    a = Actions(Rec(), Rec())
    e = a.latch()
    a.run_stop_steps(e, False)
    assert a.report() == [] and a.stops_running == 0
    e = a.latch()
    a.run_stop_steps(e)  # default: report=True
    assert [lbl for lbl, _ in a.report()] == ["Ragnar orchestrator stop", "bettercap wifi.recon off",
                                              "stop pwnagotchi.service"]


def test_scope_pause_works_even_when_stopped():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    assert a.scope_pause() == [ActionResult(True, LEFT_SCOPE_MSG)]
    a.latch()
    assert a.scope_pause() == [ActionResult(True, LEFT_SCOPE_MSG)]
    bad = Actions(Rec(pause=ActionResult(False, "Ragnar pause: unreachable")), Rec())
    assert bad.scope_pause() == [ActionResult(False, "Ragnar pause: unreachable")]
