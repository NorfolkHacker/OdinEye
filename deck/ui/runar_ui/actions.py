"""Controller intents -> backend calls. Owns the emergency-stop latch.

Emergency stop only STOPS things. It never deletes data (Ragnar's kill/wipe
endpoint is never used anywhere in this package)."""
from .snapshot import ActionResult

BLOCKED_MSG = "Stopped: Start → Resume all"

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
        self.stopped = False
        self.stop_report = []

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

    def emergency_stop(self):
        # Latch first so the banner shows at once, then run EVERY step.
        self.stopped = True
        self.stop_report = []
        results = []
        for label, target, method in _STOP_STEPS:
            res = _call(getattr(self._targets[target], method))
            self.stop_report.append((label, res))
            results.append(res)
        return results

    def resume_all(self):
        if not self.stopped:
            return []
        results = [_call(self.pwn.start_service), _call(self.ragnar.resume)]
        self.stopped = False
        self.stop_report = []
        return results
