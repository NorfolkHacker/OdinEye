"""Pwnagotchi side: face PNG (:8090/ui), bettercap REST (:8091), files on the host,
and systemctl for pwnagotchi.service (allowed for 'deck' by the polkit rule)."""
import glob
import os
import subprocess
import time
import tomllib

import requests

from .snapshot import NO_REPLY, ActionResult, FetchError, PwnState


def usb_wifi_present(sys_net: str = "/sys/class/net") -> bool:
    try:
        names = os.listdir(sys_net)
    except OSError:
        return False
    for name in names:
        base = os.path.join(sys_net, name)
        if not (os.path.exists(os.path.join(base, "wireless")) or os.path.exists(os.path.join(base, "phy80211"))):
            continue
        dev = os.path.realpath(os.path.join(base, "device"))
        if "/usb" in dev:
            return True
    return False


def list_handshakes(dirpath: str, now: float):
    """(names newest-first, age of newest in seconds or None), or None if unreadable."""
    try:
        entries = [e for e in os.scandir(dirpath) if e.is_file() and ".pcap" in e.name]
        entries.sort(key=lambda e: e.stat().st_mtime, reverse=True)
        names = tuple(e.name for e in entries)
        age = (now - entries[0].stat().st_mtime) if entries else None
    except OSError:
        return None
    return names, age


def read_allowlist(pwn_dir: str) -> tuple:
    """main.allowlist from config.toml, overridden by conf.d/*.toml in name order
    (the order pwnagotchi merges them)."""
    files = [os.path.join(pwn_dir, "config.toml")] + sorted(glob.glob(os.path.join(pwn_dir, "conf.d", "*.toml")))
    allow = ()
    for path in files:
        try:
            with open(path, "rb") as fh:
                data = tomllib.load(fh)
        except (OSError, tomllib.TOMLDecodeError):
            continue
        main = data.get("main")
        if isinstance(main, dict) and isinstance(main.get("allowlist"), list):
            allow = tuple(str(x) for x in main["allowlist"])
    return allow


class PwnClient:
    def __init__(self, cfg, http=requests, run=subprocess.run, wall=time.time, sys_net="/sys/class/net"):
        self._cfg = cfg
        self._pwn = cfg.pwn_url.rstrip("/")
        self._bc = cfg.bettercap_url.rstrip("/")
        self._auth = (cfg.bettercap_user, cfg.bettercap_pass)
        self._timeout = cfg.http_timeout
        self._action_timeout = cfg.action_timeout
        self._http = http
        self._run = run
        self._wall = wall
        self._sys_net = sys_net

    # ---- polling -------------------------------------------------------
    def _face(self):
        try:
            r = self._http.get(self._pwn + "/ui", timeout=self._timeout)
        except requests.RequestException:
            return None
        return r.content if r.status_code == 200 and r.content else None

    def _session(self):
        try:
            r = self._http.get(self._bc + "/api/session", auth=self._auth, timeout=self._timeout)
        except requests.RequestException:
            return None
        if r.status_code != 200:
            return None
        try:
            j = r.json()
        except ValueError:
            return None
        return j if isinstance(j, dict) else None

    def fetch(self) -> PwnState:
        face = self._face()
        session = self._session()
        if face is None and session is None:
            if not usb_wifi_present(self._sys_net):
                raise FetchError("No USB Wi-Fi adapter: plug in the AC1L")
            raise FetchError("Pwnagotchi not running")
        aps = recon = None
        if session is not None:
            aps = len((session.get("wifi") or {}).get("aps") or [])
            recon = any(isinstance(m, dict) and m.get("name") == "wifi" and bool(m.get("running"))
                        for m in session.get("modules") or [])
        hs = list_handshakes(os.path.join(self._cfg.pwn_dir, "handshakes"), self._wall())
        names, age = hs if hs is not None else ((), None)
        return PwnState(
            face_png=face,
            ap_count=aps,
            recon_running=recon,
            handshake_count=len(names) if hs is not None else None,
            latest_handshake=names[0] if names else None,
            latest_handshake_age=age,
            handshakes=names,
            allowlist=read_allowlist(self._cfg.pwn_dir),
        )

    # ---- actions -------------------------------------------------------
    def recon_off(self) -> ActionResult:
        return self._recon("off")

    def recon_on(self) -> ActionResult:
        return self._recon("on")

    def _recon(self, verb: str) -> ActionResult:
        try:
            r = self._http.post(self._bc + "/api/session", json={"cmd": f"wifi.recon {verb}"},
                                auth=self._auth, timeout=self._action_timeout)
        except requests.ConnectTimeout:
            return ActionResult(False, f"Pwn recon {verb}: bettercap unreachable")
        except requests.Timeout:
            return ActionResult(False, f"Pwn recon {verb}: {NO_REPLY}")
        except requests.RequestException:
            return ActionResult(False, f"Pwn recon {verb}: bettercap unreachable")
        if r.status_code == 401:
            return ActionResult(False, "Pwn: bettercap auth failed")
        try:
            j = r.json()
        except ValueError:
            j = {}
        if not isinstance(j, dict):
            j = {}
        ok = r.status_code < 400 and j.get("success", True) is not False
        if ok:
            msg = "done"
        else:
            # bettercap often answers errors in plain text, e.g. "module wifi is not running"
            text = (getattr(r, "text", "") or "").strip().splitlines()
            msg = j.get("msg") or (text[0][:80] if text else f"HTTP {r.status_code}")
            if "not running" in msg or "mon0" in msg:
                msg += " (adapter reset? use Start > Restart pwnagotchi)"
        return ActionResult(ok, f"Pwn recon {verb}: {msg}")

    def stop_service(self) -> ActionResult:
        # Blocking on purpose: e-stop step 3 reports whether the service really stopped.
        return self._systemctl("stop")

    def start_service(self) -> ActionResult:
        return self._systemctl("start", block=False)

    def restart_service(self) -> ActionResult:
        return self._systemctl("restart", block=False)

    def _systemctl(self, verb: str, block: bool = True) -> ActionResult:
        argv = ["systemctl", "--no-ask-password"] + ([] if block else ["--no-block"])
        try:
            p = self._run(argv + [verb, self._cfg.pwn_service],
                          capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as e:
            return ActionResult(False, f"systemctl {verb}: {e}")
        if p.returncode == 0:
            return ActionResult(True, f"{self._cfg.pwn_service}: {verb} {'done' if block else 'requested'}")
        err = (p.stderr or "").strip()
        low = err.lower()
        if "interactive" in low or "denied" in low or "authentication" in low:
            return ActionResult(False, f"systemctl {verb}: not permitted: install polkit rule")
        last = err.splitlines()[-1] if err else f"exit {p.returncode}"
        return ActionResult(False, f"systemctl {verb}: {last}")
