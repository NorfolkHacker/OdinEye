"""The emergency-stop flag file. While it exists the pwnagotchi quadlet's
ExecCondition refuses to start the service (udev hot-plug, reboot, by hand), and
the UI starts already STOPPED. Deleting it by hand is the manual override."""
import datetime
import os
from typing import Optional


class EstopFlag:
    def __init__(self, path: str, now=None):
        self.path = path
        self._now = now or (lambda: datetime.datetime.now().astimezone())

    def exists(self) -> bool:
        return os.path.exists(self.path)

    def since(self) -> Optional[str]:
        try:
            with open(self.path, encoding="utf-8") as f:
                return f.read().strip() or None
        except OSError:
            return None

    def write(self) -> Optional[str]:
        """Write the flag atomically. None on success, else a short error."""
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(self._now().isoformat(timespec="seconds") + "\n")
            os.replace(tmp, self.path)
            return None
        except OSError as e:
            return f"{e.strerror or e}: {e.filename or self.path}"

    def clear(self) -> Optional[str]:
        try:
            os.remove(self.path)
            return None
        except FileNotFoundError:
            return None
        except OSError as e:
            return f"{e.strerror or e}: {self.path}"
