"""Immutable data passed from pollers to the UI."""
from dataclasses import dataclass
from typing import Any, Optional


class FetchError(Exception):
    """A fetch failed; str(e) is a short user-facing reason."""


# A POST that was sent but got no answer in time: it may well have worked.
NO_REPLY = "no reply yet (requested; check status light)"


@dataclass(frozen=True)
class ActionResult:
    ok: bool
    message: str


@dataclass(frozen=True)
class RagnarState:
    status: str
    says: str
    automation_enabled: bool
    target_count: int
    port_count: int
    vulnerability_count: int
    credential_count: int
    data_count: int
    level: int
    wifi_connected: bool
    current_ssid: str
    screen_png: Optional[bytes] = None


@dataclass(frozen=True)
class PwnState:
    face_png: Optional[bytes]
    ap_count: Optional[int]
    recon_running: Optional[bool]
    handshake_count: Optional[int]
    latest_handshake: Optional[str]
    latest_handshake_age: Optional[float]
    handshakes: tuple = ()
    allowlist: tuple = ()


@dataclass(frozen=True)
class Snapshot:
    """Latest poll result. `data` is the last GOOD data (kept across failures);
    `fetched_at` is the monotonic time of the last successful fetch (None = never);
    `ok`/`error` describe the most recent attempt."""
    ok: bool
    data: Any
    error: Optional[str]
    fetched_at: Optional[float]


EMPTY = Snapshot(ok=False, data=None, error="not fetched yet", fetched_at=None)
