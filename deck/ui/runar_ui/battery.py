"""Battery percentage from sysfs (Steam Deck: /sys/class/power_supply/BAT1)."""
import os
from typing import Optional


def read_battery(root: str = "/sys/class/power_supply") -> Optional[int]:
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return None
    for name in names:
        if not name.startswith("BAT"):
            continue
        try:
            with open(os.path.join(root, name, "capacity")) as f:
                return max(0, min(100, int(f.read().strip())))
        except (OSError, ValueError):
            continue
    return None
