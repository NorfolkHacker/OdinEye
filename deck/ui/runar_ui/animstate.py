"""Map Ragnar's current action to one of six cyborg animations."""
from enum import Enum
from typing import Optional

from .freshness import Freshness


class Anim(Enum):
    IDLE = "idle"
    SCAN = "scan"
    ATTACK = "attack"
    LOOT = "loot"
    PAUSED = "paused"
    OFFLINE = "offline"


def anim_for(status: Optional[str], automation_enabled: bool, fresh: Freshness) -> Anim:
    if fresh is Freshness.OFFLINE:
        return Anim.OFFLINE
    if not automation_enabled:
        return Anim.PAUSED
    s = (status or "").strip()
    if s in ("", "IDLE") or s.startswith("LogStandalone"):
        return Anim.IDLE
    if s.endswith("Bruteforce"):
        return Anim.ATTACK
    if s.startswith("StealFiles") or s.startswith("StealData"):
        return Anim.LOOT
    return Anim.SCAN
