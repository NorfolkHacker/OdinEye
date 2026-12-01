"""Ragnar HTTP client (dashboard on 127.0.0.1:8000).

Deliberately has NO method for Ragnar's kill/wipe endpoint: on Ragnar that route
erases the database, data/ folder and repo. The emergency stop only stops things.
"""
from urllib.parse import urlparse

import requests

from .snapshot import NO_REPLY, ActionResult, FetchError, RagnarState

QUIT_TIMEOUT = (2.0, 3.0)


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def parse_status(j: dict, screen=None) -> RagnarState:
    return RagnarState(
        status=str(j.get("ragnar_status") or ""),
        says=str(j.get("ragnar_says") or ""),
        automation_enabled=bool(j.get("automation_enabled")),
        target_count=_int(j.get("target_count")),
        port_count=_int(j.get("port_count")),
        vulnerability_count=_int(j.get("vulnerability_count")),
        credential_count=_int(j.get("credential_count")),
        data_count=_int(j.get("data_count")),
        level=_int(j.get("level")),
        wifi_connected=bool(j.get("wifi_connected")),
        current_ssid=str(j.get("current_ssid") or ""),
        screen_png=screen,
    )


class RagnarClient:
    def __init__(self, cfg, http=requests):
        self.base = cfg.ragnar_url.rstrip("/")
        self.timeout = cfg.http_timeout
        self.action_timeout = cfg.action_timeout
        self.http = http
        self.want_screen = False
        port = urlparse(self.base).port
        self._where = f"(:{port})" if port else f"({self.base})"

    def fetch(self) -> RagnarState:
        try:
            r = self.http.get(self.base + "/api/status", timeout=self.timeout)
        except requests.RequestException:
            raise FetchError(f"Ragnar unreachable {self._where}") from None
        if r.status_code == 401:
            raise FetchError("Ragnar needs login")
        if r.status_code >= 400:
            raise FetchError(f"Ragnar HTTP {r.status_code}")
        try:
            j = r.json()
        except ValueError:
            raise FetchError("Ragnar sent bad JSON") from None
        if not isinstance(j, dict):
            raise FetchError("Ragnar sent bad JSON")
        screen = None
        if self.want_screen:
            try:
                s = self.http.get(self.base + "/screen.png", timeout=self.timeout)
                screen = s.content if s.status_code == 200 else None
            except requests.RequestException:
                screen = None
        return parse_status(j, screen)

    def pause(self) -> ActionResult:
        return self._post("/api/automation/orchestrator/stop", "pause")

    def pause_quick(self) -> ActionResult:
        """Pause with a short read timeout, for quitting (the window is already closed)."""
        return self._post("/api/automation/orchestrator/stop", "pause", timeout=QUIT_TIMEOUT)

    def resume(self) -> ActionResult:
        return self._post("/api/automation/orchestrator/start", "resume")

    def scan(self) -> ActionResult:
        return self._post("/api/manual/scan/network", "scan")

    def _post(self, path: str, what: str, timeout=None) -> ActionResult:
        try:
            r = self.http.post(self.base + path, json={}, timeout=timeout or self.action_timeout)
        except requests.ConnectTimeout:
            return ActionResult(False, f"Ragnar {what}: unreachable")
        except requests.Timeout:  # sent, but no answer in time: it may well have worked
            return ActionResult(False, f"Ragnar {what}: {NO_REPLY}")
        except requests.RequestException:
            return ActionResult(False, f"Ragnar {what}: unreachable")
        if r.status_code == 401:
            return ActionResult(False, "Ragnar needs login")
        try:
            j = r.json()
        except ValueError:
            j = {}
        if not isinstance(j, dict):
            j = {}
        ok = r.status_code < 400 and j.get("success", True) is not False
        msg = j.get("message") or j.get("error") or ("done" if ok else f"HTTP {r.status_code}")
        return ActionResult(ok, f"Ragnar {what}: {msg}")
