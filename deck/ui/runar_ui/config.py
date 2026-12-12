"""Endpoints, paths, timings and palette. Env vars override for the dev fakes."""
import os
from dataclasses import dataclass, replace
from urllib.parse import urlparse

LOOPBACK_HOSTS = ("127.0.0.1", "::1", "localhost")

PALETTE = {
    "bg": (0x0C, 0x0A, 0x1D),
    "panel": (0x14, 0x11, 0x30),
    "line": (0x2E, 0x28, 0x62),
    "green": (0x39, 0xFF, 0x14),
    "purple": (0xB0, 0x26, 0xFF),
    "text": (0xEB, 0xE8, 0xFF),
    "muted": (0xA9, 0xA3, 0xD6),
    "amber": (0xFF, 0xB5, 0x47),
    "red": (0xFF, 0x5D, 0x73),
}


@dataclass(frozen=True)
class Config:
    ragnar_url: str = "http://127.0.0.1:8000"
    pwn_url: str = "http://127.0.0.1:8090"
    bettercap_url: str = "http://127.0.0.1:8091"
    bettercap_user: str = "pwnagotchi"
    bettercap_pass: str = "pwnagotchi"
    pwn_dir: str = "/home/deck/runar-deck/pwnagotchi"
    pwn_service: str = "pwnagotchi.service"
    scope_file: str = "/home/deck/runar-deck/scope.json"
    scope_iface: str = "wlan0"
    scope_interval: float = 2.0
    estop_flag: str = "/home/deck/.local/state/runar-deck/estop"
    # Written by deck/scripts/check-host.sh at login when a SteamOS update reset /etc.
    host_reset_flag: str = "/home/deck/.local/state/runar-deck/host-reset"
    dashboard_url: str = "http://127.0.0.1:8000"
    poll_interval: float = 1.0
    http_timeout: float = 2.0  # polling
    action_timeout: tuple = (2.0, 12.0)  # (connect, read) for POSTs: Ragnar's stop joins up to 10 s
    stale_after: float = 5.0
    offline_after: float = 15.0
    hold_seconds: float = 3.0
    toast_seconds: float = 3.0
    width: int = 1280
    height: int = 800
    fps: int = 30


_ENV = {
    "RUNAR_RAGNAR_URL": "ragnar_url",
    "RUNAR_PWN_URL": "pwn_url",
    "RUNAR_BETTERCAP_URL": "bettercap_url",
    "RUNAR_PWN_DIR": "pwn_dir",
    "RUNAR_SCOPE_FILE": "scope_file",
    "RUNAR_ESTOP_FLAG": "estop_flag",
    "RUNAR_HOST_RESET_FLAG": "host_reset_flag",
}


def load(env=None) -> Config:
    env = os.environ if env is None else env
    overrides = {field: env[name] for name, field in _ENV.items() if env.get(name)}
    for name, field in _ENV.items():
        if field.endswith("_url") and field in overrides:
            try:
                host = urlparse(overrides[field]).hostname
            except ValueError:
                host = None
            if host not in LOOPBACK_HOSTS:
                raise ValueError(f"{name}={overrides[field]!r}: only loopback hosts "
                                 f"({', '.join(LOOPBACK_HOSTS)}) are allowed")
    cfg = replace(Config(), **overrides)
    if "ragnar_url" in overrides:
        cfg = replace(cfg, dashboard_url=overrides["ragnar_url"])
    return cfg
