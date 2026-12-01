"""Controller intents -> backend calls. Owns the emergency-stop latch.

Emergency stop only STOPS things. It never deletes data (Ragnar's kill/wipe
endpoint is never used anywhere in this package).

Threading: latch() runs on the UI thread, the stop steps on a dedicated stop
thread and everything else on the action thread. `stopped`, `stop_report`,
`epoch`, `stops_running` and the stop flag file change only under `_lock`; every
stop bumps `epoch` so a resume that was already in flight can tell that a newer
stop landed and back off."""
import threading
from typing import Optional

from .snapshot import ActionResult

BLOCKED_MSG = "Stopped: Start → Resume all"
RESUME_ABORTED_MSG = "Resume cancelled: emergency stop"
STOP_RUNNING_MSG = "Stop still running"
LEFT_SCOPE_MSG = "Left scope: Ragnar paused"

_STOP_STEPS = (
    ("Ragnar orchestrator stop", "ragnar", "pause"),
    ("bettercap wifi.recon off", "pwn", "recon_off"),
    ("stop pwnagotchi.service", "pwn", "stop_service"),
)


def _call(fn) -> ActionResult:
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - every step must run
        return ActionResult(False, f"{type(e).__name__}: {e}")


class Actions:
    def __init__(self, ragnar, pwn, flag=None):
        self._targets = {"ragnar": ragnar, "pwn": pwn}
        self.ragnar = ragnar
        self.pwn = pwn
        self.flag = flag
        self._lock = threading.Lock()
        self.stopped = False
        self.stop_report = []
        self.epoch = 0
        self.stops_running = 0
        self.since = None  # set when STOPPED was restored from the flag file at start-up

    def _blocked(self):
        return [ActionResult(False, BLOCKED_MSG)] if self.stopped else None

    def toggle_ragnar(self, automation_enabled: bool):
        if (b := self._blocked()):
            return b
        return [_call(self.ragnar.pause if automation_enabled else self.ragnar.resume)]

    def toggle_pwn(self, recon_running):
        if (b := self._blocked()):
            return b
        if recon_running is None:
            return [ActionResult(False, "Pwnagotchi not running")]
        return [_call(self.pwn.recon_off if recon_running else self.pwn.recon_on)]

    def scan(self):
        if (b := self._blocked()):
            return b
        return [_call(self.ragnar.scan)]

    def restart_pwn(self):
        if (b := self._blocked()):
            return b
        return [_call(self.pwn.restart_service)]

    def scope_pause(self):
        """Pause Ragnar because the Deck is out of scope. Never blocked: pausing is always safe."""
        r = _call(self.ragnar.pause)
        return [ActionResult(r.ok, LEFT_SCOPE_MSG if r.ok else r.message)]

    # ---- emergency stop ------------------------------------------------
    def latch(self) -> int:
        """Latch STOPPED at once and write the stop flag. Returns the new stop epoch."""
        with self._lock:
            err = self.flag.write() if self.flag else None
            self.stopped = True
            self.since = None
            self.stop_report = [("persist stop flag", ActionResult(False, err))] if err else []
            self.epoch += 1
            self.stops_running += 1
            return self.epoch

    def restore(self) -> Optional[int]:
        """At start-up: latch STOPPED again if the flag survived (UI restart, reboot).
        Returns the stop epoch, or None if there is no flag. The caller must re-apply
        the stop steps for that epoch (run_stop_steps(epoch, False)): until they
        finish, stops_running refuses "Resume all"."""
        if not (self.flag and self.flag.exists()):
            return None
        with self._lock:
            self.stopped = True
            self.since = self.flag.since() or "unknown"
            self.stop_report = []
            self.epoch += 1
            self.stops_running += 1
            return self.epoch

    def report(self) -> list:
        with self._lock:
            return list(self.stop_report)

    def run_stop_steps(self, epoch=None, report=True):
        """Run EVERY stop step even if earlier ones fail. Writes the banner report
        only while `epoch` is still the latest stop, and only if `report` (a stop
        restored at start-up keeps its "STILL ACTIVE (since ...)" banner)."""
        results = []
        try:
            for label, target, method in _STOP_STEPS:
                res = _call(getattr(self._targets[target], method))
                with self._lock:
                    if report and (epoch is None or epoch == self.epoch):
                        self.stop_report = self.stop_report + [(label, res)]
                results.append(res)
        finally:
            with self._lock:
                if self.stops_running > 0:
                    self.stops_running -= 1
        return results

    def emergency_stop(self):
        return self.run_stop_steps(self.latch())

    def sweep(self, epoch: int):
        """Re-apply the stop from the action queue, so an action that passed its
        _blocked() check before the latch cannot leave things running."""
        with self._lock:
            if not self.stopped or epoch != self.epoch:
                return []
        return [_call(self.ragnar.pause), _call(self.pwn.recon_off)]

    def resume_all(self, ragnar_allowed: bool = True, scope_reason: str = ""):
        with self._lock:
            if not self.stopped:
                return []
            if self.stops_running:
                return [ActionResult(False, STOP_RUNNING_MSG)]
            epoch = self.epoch
            err = self.flag.clear() if self.flag else None  # before start: ExecCondition checks it
            if err:
                return [ActionResult(False, f"Could not clear stop flag: {err}")]
        results = [_call(self.pwn.start_service)]
        with self._lock:
            if epoch != self.epoch:
                return results + [ActionResult(False, RESUME_ABORTED_MSG)]
        if ragnar_allowed:
            results.append(_call(self.ragnar.resume))
        else:
            results.append(ActionResult(False, f"Ragnar stays paused: {scope_reason}"))
        with self._lock:
            if epoch != self.epoch:
                return results + [ActionResult(False, RESUME_ABORTED_MSG)]
            self.stopped = False
            self.since = None
            self.stop_report = []
        return results
