"""Keep the Deck awake while Ragnar or pwnagotchi is active, by holding a
`systemd-inhibit ... sleep infinity` child process."""
import subprocess

INHIBIT_ARGV = [
    "systemd-inhibit", "--what=sleep:idle", "--who=Runar-Deck",
    "--why=Ragnar/Pwnagotchi active", "--mode=block", "sleep", "infinity",
]


class Inhibitor:
    def __init__(self, popen=subprocess.Popen):
        self._popen = popen
        self._proc = None
        self.available = True

    @property
    def active(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def set(self, active: bool) -> None:
        if active:
            if self.active or not self.available:
                return
            try:
                self._proc = self._popen(INHIBIT_ARGV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self._proc = None
                self.available = False
        elif self._proc is not None:
            proc, self._proc = self._proc, None
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()

    def close(self) -> None:
        self.set(False)
