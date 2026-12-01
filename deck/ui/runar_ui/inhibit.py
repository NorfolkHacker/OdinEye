"""Keep the Deck awake while Ragnar or pwnagotchi is active, by holding a
`systemd-inhibit ... sleep infinity` child process."""
import ctypes
import signal
import subprocess

INHIBIT_ARGV = [
    "systemd-inhibit", "--what=sleep:idle", "--who=Runar-Deck",
    "--why=Ragnar/Pwnagotchi active", "--mode=block", "sleep", "infinity",
]

PR_SET_PDEATHSIG = 1
MAX_SELF_EXITS = 3

# Loaded once at import: dlopen() in a child forked from a threaded process can
# deadlock on locks held by other threads, so the preexec hook must not load it.
try:
    _LIBC = ctypes.CDLL("libc.so.6", use_errno=True)
except OSError:
    _LIBC = None


def _die_with_parent():
    """Runs in the child before exec: get SIGTERM if the UI process dies."""
    if _LIBC is not None:
        _LIBC.prctl(PR_SET_PDEATHSIG, signal.SIGTERM)


class Inhibitor:
    def __init__(self, popen=subprocess.Popen):
        self._popen = popen
        self._proc = None
        self._deaths = 0
        self.available = True

    @property
    def active(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def set(self, active: bool) -> None:
        if active:
            if self.active or not self.available:
                return
            if self._proc is not None:  # child exited on its own
                self._deaths += 1
                if self._deaths >= MAX_SELF_EXITS:
                    self.available = False
                    self._proc = None
                    return
            try:
                self._proc = self._popen(INHIBIT_ARGV, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL,
                                         preexec_fn=_die_with_parent)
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
