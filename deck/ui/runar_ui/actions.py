"""Controller intents -> backend calls. Owns the emergency-stop latch.

Emergency stop only STOPS things. It never deletes data (Ragnar's kill/wipe
endpoint is never used anywhere in this package).

Threading: latch() runs on the UI thread, the stop steps on a dedicated stop
thread and everything else on the action thread. `stopped`, `stop_report` and
`epoch` change only under `_lock`; every stop bumps `epoch` so a resume that
was already in flight can tell that a newer stop landed and back off."""
import threading

from .snapshot import ActionResult

BLOCKED_MSG = "Stopped: Start → Resume all"
RESUME_ABORTED_MSG = "Resume cancelled: emergency stop"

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
    def __init__(self, ragnar, pwn):
        self._targets = {"ragnar": ragnar, "pwn": pwn}
        self.ragnar = ragnar
        self.pwn = pwn
        self._lock = threading.Lock()
        self.stopped = False
        self.stop_report = []
        self.epoch = 0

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

    # ---- emergency stop ------------------------------------------------
    def latch(self) -> int:
        """Latch STOPPED at once (no I/O). Returns the new stop epoch."""
        with self._lock:
            self.stopped = True
            self.stop_report = []
            self.epoch += 1
            return self.epoch

    def report(self) -> list:
        with self._lock:
            return list(self.stop_report)

    def run_stop_steps(self, epoch=None):
        """Run EVERY stop step even if earlier ones fail. Writes the banner report
        only while `epoch` is still the latest stop."""
        results = []
        for label, target, method in _STOP_STEPS:
            res = _call(getattr(self._targets[target], method))
            with self._lock:
                if epoch is None or epoch == self.epoch:
                    self.stop_report = self.stop_report + [(label, res)]
            results.append(res)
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

    def resume_all(self):
        with self._lock:
            if not self.stopped:
                return []
            epoch = self.epoch
        results = [_call(self.pwn.start_service)]
        with self._lock:
            if epoch != self.epoch:
                return results + [ActionResult(False, RESUME_ABORTED_MSG)]
        results.append(_call(self.ragnar.resume))
        with self._lock:
            if epoch != self.epoch:
                return results + [ActionResult(False, RESUME_ABORTED_MSG)]
            self.stopped = False
            self.stop_report = []
        return results
