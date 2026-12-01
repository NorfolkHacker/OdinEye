"""Live / stale / offline classification of a snapshot."""
from enum import Enum

from .snapshot import Snapshot


class Freshness(Enum):
    LIVE = "live"
    STALE = "stale"
    OFFLINE = "offline"


def freshness(snap: Snapshot, now: float, stale_after: float = 5.0, offline_after: float = 15.0) -> Freshness:
    if snap.fetched_at is None:
        return Freshness.OFFLINE
    age = now - snap.fetched_at
    if age < stale_after:
        return Freshness.LIVE
    if age < offline_after:
        return Freshness.STALE
    return Freshness.OFFLINE
