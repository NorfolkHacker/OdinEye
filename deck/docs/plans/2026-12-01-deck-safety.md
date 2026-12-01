# Runar-Deck Safety (Phase 4a) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ragnar may only run while the Deck is on a network listed in `scope.json`. It boots paused with attacks off, it is paused when the Deck leaves scope or the UI quits, and the emergency stop survives a re-plug, reboot or UI restart.

**Architecture:**
- A new `scope.py` reads `scope.json` and the live wlan0 SSID and IPs (`iw`, `ip -j`). It is polled by a third `Poller`.
- `App` gates **A**/Resume on it and auto-pauses Ragnar when it is seen running out of scope.
- A new `estop.py` flag file is written on latch and removed by "Resume all". The pwnagotchi quadlet's `ExecCondition=` refuses to start while the flag exists.
- Ragnar's `manual_mode` and `enable_attacks` are enforced through the existing `enforced.json` mechanism.

**Tech Stack:** Python ≥ 3.11, pygame, requests, pytest. Host tools `iw` and `iproute2` (`ip -j`) on SteamOS. systemd `ExecCondition=` in the podman quadlet.

**Spec:** `deck/docs/2026-12-01-deck-safety-design.md`. Read it first. Also read `deck/docs/2026-12-01-deck-ui-design.md` for the Phase 3 UI this builds on.

## Global Constraints

- **In scope** means wlan0's SSID is listed (exact, case-sensitive) **and** one of its IPv4 addresses is inside a CIDR listed *for that same SSID*. Anything missing, broken, failing or stale over 15 s counts as **out of scope** (fail closed).
- **Paths:**
  - scope file `/home/deck/runar-deck/scope.json` (env `RUNAR_SCOPE_FILE`);
  - stop flag `/home/deck/.local/state/runar-deck/estop` (env `RUNAR_ESTOP_FLAG`);
  - scope interface `wlan0`;
  - scope poll every 2.0 s;
  - tool timeout 2.0 s.
- **Enforced Ragnar config:** `"manual_mode": true`, `"enable_attacks": false`.
- **Scope never touches pwnagotchi:** leaving scope pauses **Ragnar only**. Pwnagotchi keeps its own allowlist.
- **No wipe:** never call Ragnar's kill/wipe endpoint, and don't write its literal path in `runar_ui/*.py`. `tests/test_ragnar.py::test_no_wipe_anywhere` enforces this.
- **Loopback:** all URLs stay loopback.
- **UI text:** ASCII plus `→` and `·`. SSIDs are data and are shown as they are.
- **Toast and label strings (exact):**
  - toasts: `Out of scope: <reason>`, `Left scope: Ragnar paused`, `Stop still running`, `Ragnar stays paused: <reason>`, `Could not clear stop flag: <error>`;
  - bar labels: `RAGNAR IN SCOPE: <ssid>`, `RAGNAR OUT OF SCOPE (<ssid or no Wi-Fi>)`, `SCOPE FILE MISSING`, `SCOPE FILE BROKEN`;
  - banner: `EMERGENCY STOP: STILL ACTIVE`.
- **Where the work happens:** everything is under `deck/` on branch `feat/deck-safety`. Stage files by path, never `git add -A`. The commit trailer names the implementing model. Never push.
- **Running things:** run from the repo root `/home/norfolkhacker/runar-deck/ragnar`. Tests: `cd deck/ui && .venv/bin/pytest -q -W error`. The suite is 169 passing at the start.

**Clarifications of the spec, decided here:**
- **(a) Auto-pause re-arming.** The spec says both "once per scope epoch" and "re-pause within 2 s if started from the dashboard". These are reconciled like this:
  - The guard pauses Ragnar when it is seen running out of scope.
  - It re-arms when Ragnar is seen paused or the Deck is back in scope.
  - While Ragnar still shows as running, it retries at most every 15 s, in case the pause failed.
- **(b) Quit-pause timeout.** It uses a new `RagnarClient.pause_quick()` with a `(2.0, 3.0)` timeout, so quit waits at most about 3 s on Ragnar.
- **(c) Restored stop.** A stop restored from the flag at start-up has `stop_report == []` and `Actions.since` set. The banner then reads `EMERGENCY STOP: STILL ACTIVE` with a `since YYYY-MM-DD HH:MM` line.
- **(d) Typo.** The spec's "HomeLab?" reason text was a typo. The reason is `HomeLab not in scope list`.

## File map

```
deck/config/enforced.json             Task 1  + manual_mode, enable_attacks
deck/config/scope.example.json        Task 1  new
deck/quadlets/pwnagotchi.container    Task 1  + ExecCondition
deck/ui/runar_ui/config.py            Task 1  + scope_file, scope_iface, scope_interval, estop_flag
deck/ui/runar_ui/scope.py             Task 2  new: Network, ScopeFile, Link, Scope, load_scope, parse_iw, parse_ip_json, current_link, check, ScopeClient, short_path
deck/ui/runar_ui/estop.py             Task 3  new: EstopFlag
deck/ui/runar_ui/actions.py           Task 3  flag, stops_running, since, restore(), scope_pause(), resume_all(ragnar_allowed, scope_reason)
deck/ui/runar_ui/ragnar.py            Task 4  + pause_quick(), _post(timeout=)
deck/ui/runar_ui/model.py             Task 4  + scope, stop_since, menu_disabled
deck/ui/runar_ui/app.py               Task 4  scope poller, A gate, scope guard, resume guard, quit_pause, main wiring
deck/ui/runar_ui/views.py             Task 5  scope bar label + hint, greyed menu item, STILL ACTIVE banner
deck/ui/runar_ui/dev/fake_backends.py Task 6  --ssid/--ip fake iw/ip + scope.json + estop path
/home/norfolkhacker/runar-deck/PLAN.md, spec status   Task 7
```

---

### Task 1: Config, enforced Ragnar settings, example scope, quadlet condition

**Files:**
- Modify: `deck/ui/runar_ui/config.py`
- Modify: `deck/config/enforced.json` (whole file shown)
- Create: `deck/config/scope.example.json`
- Modify: `deck/quadlets/pwnagotchi.container` (`[Service]` section)
- Test: `deck/ui/tests/test_safety_config.py`

**Interfaces:**
- Produces: `Config.scope_file: str`, `Config.scope_iface: str`, `Config.scope_interval: float`, `Config.estop_flag: str`. The env overrides are `RUNAR_SCOPE_FILE` and `RUNAR_ESTOP_FLAG`.

- [ ] **Step 1: Write the failing test**

`deck/ui/tests/test_safety_config.py`:
```python
import json
import os
import re

from runar_ui.config import Config, load

DECK = os.path.join(os.path.dirname(__file__), "..", "..")


def test_safety_defaults():
    c = Config()
    assert c.scope_file == "/home/deck/runar-deck/scope.json"
    assert c.scope_iface == "wlan0"
    assert c.scope_interval == 2.0
    assert c.estop_flag == "/home/deck/.local/state/runar-deck/estop"


def test_safety_env_overrides():
    c = load({"RUNAR_SCOPE_FILE": "/tmp/s.json", "RUNAR_ESTOP_FLAG": "/tmp/estop"})
    assert c.scope_file == "/tmp/s.json" and c.estop_flag == "/tmp/estop"


def test_enforced_ragnar_boots_paused_with_attacks_off():
    with open(os.path.join(DECK, "config", "enforced.json")) as f:
        e = json.load(f)
    assert e["manual_mode"] is True
    assert e["enable_attacks"] is False
    assert e["web_bind_interface"] == "lo"  # earlier settings kept


def test_scope_example_shape():
    with open(os.path.join(DECK, "config", "scope.example.json")) as f:
        s = json.load(f)
    assert s["networks"] and all(n["ssid"] and n["cidrs"] for n in s["networks"])


def test_quadlet_exec_condition_uses_the_ui_flag_path():
    with open(os.path.join(DECK, "quadlets", "pwnagotchi.container")) as f:
        q = f.read()
    m = re.search(r"^ExecCondition=/usr/bin/test ! -e (\S+)$", q, re.M)
    assert m, "ExecCondition line missing"
    assert m.group(1) == Config().estop_flag
    assert q.index("[Service]") < m.start()
```

- [ ] **Step 2: Run to confirm it fails**

Run: `cd deck/ui && .venv/bin/pytest -q tests/test_safety_config.py`
Expected: FAIL. `AttributeError: 'Config' object has no attribute 'scope_file'`, plus KeyError and missing-file failures.

- [ ] **Step 3: Implement**

In `deck/ui/runar_ui/config.py`, add these four fields to `Config` directly after `pwn_service: str = "pwnagotchi.service"`:
```python
    scope_file: str = "/home/deck/runar-deck/scope.json"
    scope_iface: str = "wlan0"
    scope_interval: float = 2.0
    estop_flag: str = "/home/deck/.local/state/runar-deck/estop"
```
and extend `_ENV` so it reads:
```python
_ENV = {
    "RUNAR_RAGNAR_URL": "ragnar_url",
    "RUNAR_PWN_URL": "pwn_url",
    "RUNAR_BETTERCAP_URL": "bettercap_url",
    "RUNAR_PWN_DIR": "pwn_dir",
    "RUNAR_SCOPE_FILE": "scope_file",
    "RUNAR_ESTOP_FLAG": "estop_flag",
}
```
The loopback check in `load()` only looks at fields ending in `_url`, so the new paths are not affected.

Replace `deck/config/enforced.json` with:
```json
{
  "_comment": "Applied over config/shared_config.json on every container start (deck/bin/ragnar-entry.sh). Keys starting with _ are ignored.",

  "web_bind_interface": "lo",

  "wifi_default_interface": "wlan0",
  "wifi_allowed_scan_interfaces": ["wlan0"],
  "wifi_multi_scan_max_interfaces": 1,
  "wifi_external_interface_hint": "",

  "wifi_auto_ap_fallback": false,
  "wardriving_enabled": false,

  "_comment_safety": "Phase 4a: Ragnar always boots paused (only the Runar-Deck UI resumes it, and only in scope) and never runs brute-force or file-stealing actions.",
  "manual_mode": true,
  "enable_attacks": false
}
```

Create `deck/config/scope.example.json`:
```json
{
  "_comment": "Copy to ~/runar-deck/scope.json and list ONLY networks you own or have written permission to test. Ragnar can be resumed only while wlan0 is on one of these SSIDs AND has an IPv4 address inside one of that SSID's CIDRs.",
  "networks": [
    {"ssid": "HomeLab", "cidrs": ["192.168.1.0/24"]}
  ]
}
```

In `deck/quadlets/pwnagotchi.container`, make the `[Service]` section read:
```
[Service]
Restart=on-failure
RestartSec=15
TimeoutStartSec=300
TimeoutStopSec=30
# Phase 4a: never start while the Runar-Deck emergency stop is active. The UI
# writes this flag on STOP and "Resume all" removes it, so neither the udev
# hot-plug rule nor a reboot can bring pwnagotchi back while stopped.
ExecCondition=/usr/bin/test ! -e /home/deck/.local/state/runar-deck/estop
```

- [ ] **Step 4: Run the tests**

Run: `cd deck/ui && .venv/bin/pytest -q tests/test_safety_config.py`, then run the full suite.
Expected: 5 passed, and the full suite 174 passed.

- [ ] **Step 5: Commit**

```bash
git add deck/ui/runar_ui/config.py deck/config/enforced.json deck/config/scope.example.json deck/quadlets/pwnagotchi.container deck/ui/tests/test_safety_config.py
git commit -m "deck: Ragnar boots paused with attacks off; scope/estop config; quadlet honours the stop flag

Co-Authored-By: <your model trailer>"
```

---

### Task 2: Scope check (`scope.py`)

**Files:**
- Create: `deck/ui/runar_ui/scope.py`
- Test: `deck/ui/tests/test_scope.py`

**Interfaces:**
- Consumes: `Config.scope_file`, `Config.scope_iface` (Task 1).
- Produces (frozen dataclasses):
  - `Network(ssid: str, cidrs: tuple)`;
  - `ScopeFile(state: str, networks: tuple = (), reason: str = "", path: str = "")`, where state is `"ok"`, `"missing"` or `"broken"`;
  - `Link(ssid: str | None, ips: tuple = ())`;
  - `Scope(in_scope: bool, ssid: str | None, ips: tuple, matched: str | None, reason: str, file_state: str = "ok")`.
- Produces (functions):
  - `short_path(path) -> str`;
  - `load_scope(path) -> ScopeFile`;
  - `parse_iw(text) -> str | None`;
  - `parse_ip_json(text) -> tuple[str, ...]`;
  - `current_link(iface, run=subprocess.run) -> Link`;
  - `check(scope_file, link) -> Scope`;
  - `ScopeClient(cfg, run=subprocess.run).fetch() -> Scope`, which never raises.

- [ ] **Step 1: Write the failing test**

`deck/ui/tests/test_scope.py`:
```python
import json
import subprocess

import pytest

from runar_ui.config import load
from runar_ui.scope import (Link, ScopeClient, check, current_link, load_scope, parse_ip_json, parse_iw,
                            short_path)

IW_CONNECTED = "Connected to aa:bb:cc:00:00:01 (on wlan0)\n\tSSID: HomeLab\n\tfreq: 2437\n\tsignal: -48 dBm\n"
IW_DOWN = "Not connected.\n"
IP_JSON = json.dumps([{"ifindex": 3, "ifname": "wlan0",
                       "addr_info": [{"family": "inet", "local": "192.168.1.50", "prefixlen": 24}]}])
IP_TWO = json.dumps([{"ifname": "wlan0", "addr_info": [
    {"family": "inet", "local": "10.9.9.9", "prefixlen": 8},
    {"family": "inet", "local": "192.168.1.7", "prefixlen": 24}]}])
GOOD = {"networks": [{"ssid": "HomeLab", "cidrs": ["192.168.1.0/24"]},
                     {"ssid": "Lab-5G", "cidrs": ["10.20.0.0/16", "10.21.0.0/16"]}]}


def write(tmp_path, data):
    p = tmp_path / "scope.json"
    p.write_text(data if isinstance(data, str) else json.dumps(data))
    return str(p)


def good(tmp_path):
    return load_scope(write(tmp_path, GOOD))


def test_parse_iw():
    assert parse_iw(IW_CONNECTED) == "HomeLab"
    assert parse_iw(IW_DOWN) is None
    assert parse_iw("") is None


def test_parse_ip_json():
    assert parse_ip_json(IP_JSON) == ("192.168.1.50",)
    assert parse_ip_json(IP_TWO) == ("10.9.9.9", "192.168.1.7")
    assert parse_ip_json("not json") == ()
    assert parse_ip_json("[]") == ()


def test_short_path():
    assert short_path("/home/deck/runar-deck/scope.json") == "~/runar-deck/scope.json"
    assert short_path("/etc/x") == "/etc/x"


def test_load_ok(tmp_path):
    sf = good(tmp_path)
    assert sf.state == "ok"
    assert [n.ssid for n in sf.networks] == ["HomeLab", "Lab-5G"]


def test_load_missing(tmp_path):
    assert load_scope(str(tmp_path / "nope.json")).state == "missing"


@pytest.mark.parametrize("data,reason", [
    ("{oops", "not valid JSON"),
    ({"nets": []}, '"networks" must be a list'),
    ({"networks": [{"cidrs": ["10.0.0.0/8"]}]}, "networks[0].ssid must be a non-empty string"),
    ({"networks": [{"ssid": "A", "cidrs": []}]}, "networks[0].cidrs must be a non-empty list"),
    ({"networks": [{"ssid": "A", "cidrs": ["10.20.0.0/33"]}]}, 'networks[0].cidrs[0] "10.20.0.0/33" is not a network'),
    ({"networks": [{"ssid": "A", "cidrs": [5]}]}, "networks[0].cidrs[0] 5 is not a network"),
])
def test_load_broken(tmp_path, data, reason):
    sf = load_scope(write(tmp_path, data))
    assert sf.state == "broken"
    assert reason in sf.reason


def test_check_in_scope(tmp_path):
    s = check(good(tmp_path), Link("HomeLab", ("192.168.1.50",)))
    assert s.in_scope and s.matched == "HomeLab" and s.reason == "in scope: HomeLab"


def test_check_second_cidr_and_second_ip(tmp_path):
    assert check(good(tmp_path), Link("Lab-5G", ("8.8.8.8", "10.21.3.4"))).in_scope


def test_check_ip_outside(tmp_path):
    s = check(good(tmp_path), Link("HomeLab", ("10.0.0.5",)))
    assert not s.in_scope and s.reason == "10.0.0.5 not in 192.168.1.0/24"
    s = check(good(tmp_path), Link("Lab-5G", ("1.2.3.4",)))
    assert s.reason == "1.2.3.4 not in 10.20.0.0/16, 10.21.0.0/16"


def test_check_wrong_ssid_right_ip(tmp_path):
    s = check(good(tmp_path), Link("Evil", ("192.168.1.50",)))
    assert not s.in_scope and s.reason == "Evil not in scope list"


def test_check_ssid_is_case_sensitive(tmp_path):
    assert not check(good(tmp_path), Link("homelab", ("192.168.1.50",))).in_scope


def test_check_no_wifi_and_no_ip(tmp_path):
    assert check(good(tmp_path), Link(None, ())).reason == "no Wi-Fi"
    assert check(good(tmp_path), Link("HomeLab", ())).reason == "HomeLab: no IPv4 address"


def test_check_file_states(tmp_path):
    m = check(load_scope("/home/deck/runar-deck/does-not-exist.json"), Link("HomeLab", ("192.168.1.50",)))
    assert not m.in_scope and m.file_state == "missing"
    assert m.reason == "scope file missing: ~/runar-deck/does-not-exist.json"
    b = check(load_scope(write(tmp_path, "{oops")), Link("HomeLab", ("192.168.1.50",)))
    assert not b.in_scope and b.file_state == "broken" and b.reason.startswith("scope file broken: ")


class Run:
    def __init__(self, outputs):
        self.outputs = outputs
        self.calls = []

    def __call__(self, argv, **kw):
        self.calls.append((argv, kw))
        out = self.outputs[argv[0]]
        if isinstance(out, BaseException):
            raise out
        rc, text = out
        return subprocess.CompletedProcess(argv, rc, text, "")


def test_current_link_ok():
    run = Run({"iw": (0, IW_CONNECTED), "ip": (0, IP_JSON)})
    assert current_link("wlan0", run) == Link("HomeLab", ("192.168.1.50",))
    assert run.calls[0][0] == ["iw", "dev", "wlan0", "link"]
    assert run.calls[1][0] == ["ip", "-j", "-4", "addr", "show", "dev", "wlan0"]
    assert run.calls[0][1]["timeout"] == 2.0


def test_current_link_tool_failures():
    run = Run({"iw": FileNotFoundError("iw"), "ip": subprocess.TimeoutExpired("ip", 2)})
    assert current_link("wlan0", run) == Link(None, ())
    assert current_link("wlan0", Run({"iw": (1, ""), "ip": (1, "")})) == Link(None, ())


def test_scope_client_never_raises(tmp_path):
    cfg = load({"RUNAR_SCOPE_FILE": write(tmp_path, GOOD)})
    assert ScopeClient(cfg, run=Run({"iw": (0, IW_CONNECTED), "ip": (0, IP_JSON)})).fetch().in_scope

    def boom(*a, **k):
        raise RuntimeError("x")
    s = ScopeClient(cfg, run=boom).fetch()
    assert not s.in_scope and s.reason == "scope check failed: RuntimeError"
```

- [ ] **Step 2: Run to confirm it fails**

Run: `cd deck/ui && .venv/bin/pytest -q tests/test_scope.py`
Expected: `ModuleNotFoundError: No module named 'runar_ui.scope'`.

- [ ] **Step 3: Implement**

`deck/ui/runar_ui/scope.py`:
```python
"""Ragnar scope lock: is the Deck's Wi-Fi a network the user listed in scope.json?

In scope = wlan0's SSID is listed (exact, case-sensitive) AND one of its IPv4
addresses is inside one of the CIDRs listed for that same SSID. A missing or
broken file, a failing tool or no Wi-Fi all count as OUT of scope."""
import ipaddress
import json
import os
import subprocess
from dataclasses import dataclass
from typing import Optional

TOOL_TIMEOUT = 2.0


@dataclass(frozen=True)
class Network:
    ssid: str
    cidrs: tuple


@dataclass(frozen=True)
class ScopeFile:
    state: str  # "ok" | "missing" | "broken"
    networks: tuple = ()
    reason: str = ""
    path: str = ""


@dataclass(frozen=True)
class Link:
    ssid: Optional[str]
    ips: tuple = ()


@dataclass(frozen=True)
class Scope:
    in_scope: bool
    ssid: Optional[str]
    ips: tuple
    matched: Optional[str]
    reason: str
    file_state: str = "ok"


def short_path(path: str) -> str:
    for home in ("/home/deck/", os.path.expanduser("~") + "/"):
        if path.startswith(home):
            return "~/" + path[len(home):]
    return path


def _broken(path, reason):
    return ScopeFile("broken", reason=reason, path=path)


def load_scope(path: str) -> ScopeFile:
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except FileNotFoundError:
        return ScopeFile("missing", path=path)
    except OSError as e:
        return _broken(path, f"cannot read: {e.strerror or e}")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        return _broken(path, f"not valid JSON (line {e.lineno})")
    nets = data.get("networks") if isinstance(data, dict) else None
    if not isinstance(nets, list):
        return _broken(path, '"networks" must be a list')
    out = []
    for i, n in enumerate(nets):
        if not isinstance(n, dict) or not isinstance(n.get("ssid"), str) or not n["ssid"]:
            return _broken(path, f"networks[{i}].ssid must be a non-empty string")
        cidrs = n.get("cidrs")
        if not isinstance(cidrs, list) or not cidrs:
            return _broken(path, f"networks[{i}].cidrs must be a non-empty list")
        parsed = []
        for j, c in enumerate(cidrs):
            try:
                if not isinstance(c, str):
                    raise ValueError(c)
                parsed.append(ipaddress.ip_network(c, strict=False))
            except ValueError:
                return _broken(path, f"networks[{i}].cidrs[{j}] {json.dumps(c)} is not a network")
        out.append(Network(n["ssid"], tuple(parsed)))
    return ScopeFile("ok", tuple(out), path=path)


def parse_iw(text: str) -> Optional[str]:
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("SSID:"):
            return s[len("SSID:"):].strip() or None
    return None


def parse_ip_json(text: str) -> tuple:
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return ()
    ips = []
    for iface in data if isinstance(data, list) else []:
        for a in (iface.get("addr_info") or []) if isinstance(iface, dict) else []:
            if isinstance(a, dict) and a.get("family") == "inet" and isinstance(a.get("local"), str):
                ips.append(a["local"])
    return tuple(ips)


def _out(run, argv):
    try:
        p = run(argv, capture_output=True, text=True, timeout=TOOL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def current_link(iface: str, run=subprocess.run) -> Link:
    ssid = parse_iw(_out(run, ["iw", "dev", iface, "link"]) or "")
    ips = parse_ip_json(_out(run, ["ip", "-j", "-4", "addr", "show", "dev", iface]) or "[]")
    return Link(ssid, ips)


def _addr(ip):
    try:
        return ipaddress.ip_address(ip)
    except ValueError:
        return None


def check(sf: ScopeFile, link: Link) -> Scope:
    def out(reason, file_state="ok"):
        return Scope(False, link.ssid, link.ips, None, reason, file_state)

    if sf.state == "missing":
        return out(f"scope file missing: {short_path(sf.path)}", "missing")
    if sf.state == "broken":
        return out(f"scope file broken: {sf.reason}", "broken")
    if not link.ssid:
        return out("no Wi-Fi")
    nets = [n for n in sf.networks if n.ssid == link.ssid]
    if not nets:
        return out(f"{link.ssid} not in scope list")
    if not link.ips:
        return out(f"{link.ssid}: no IPv4 address")
    for n in nets:
        for ip in link.ips:
            a = _addr(ip)
            if a is not None and any(a in c for c in n.cidrs):
                return Scope(True, link.ssid, link.ips, n.ssid, f"in scope: {n.ssid}")
    cidrs = ", ".join(str(c) for n in nets for c in n.cidrs)
    return out(f"{link.ips[0]} not in {cidrs}")


class ScopeClient:
    def __init__(self, cfg, run=subprocess.run):
        self._cfg = cfg
        self._run = run

    def fetch(self) -> Scope:
        try:
            return check(load_scope(self._cfg.scope_file), current_link(self._cfg.scope_iface, self._run))
        except Exception as e:  # noqa: BLE001 - fail closed, never raise into the poller
            return Scope(False, None, (), None, f"scope check failed: {type(e).__name__}")
```

- [ ] **Step 4: Run the tests**

Run: `cd deck/ui && .venv/bin/pytest -q -W error tests/test_scope.py`, then the full suite.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add deck/ui/runar_ui/scope.py deck/ui/tests/test_scope.py
git commit -m "deck/ui: scope check (scope.json + live wlan0 SSID/IPv4), fail closed

Co-Authored-By: <your model trailer>"
```

---

### Task 3: Stop flag file and Actions changes

**Files:**
- Create: `deck/ui/runar_ui/estop.py`
- Modify: `deck/ui/runar_ui/actions.py`. The whole new file is shown below.
- Test: `deck/ui/tests/test_estop.py` and `deck/ui/tests/test_safety_actions.py`

**Interfaces:**
- Produces: `EstopFlag(path, now=None)` with:
  - `.path`;
  - `.exists() -> bool`;
  - `.since() -> str | None`;
  - `.write() -> str | None` (None means OK, otherwise a short error);
  - `.clear() -> str | None`.
- Produces: `Actions(ragnar, pwn, flag=None)`. It keeps every existing method and attribute and adds:
  - attributes `flag`, `stops_running: int` and `since: str | None`;
  - `restore() -> bool`;
  - `scope_pause() -> list[ActionResult]`;
  - `resume_all(ragnar_allowed: bool = True, scope_reason: str = "")`.
- Produces constants: `STOP_RUNNING_MSG = "Stop still running"`, `LEFT_SCOPE_MSG = "Left scope: Ragnar paused"`.
- `latch()` writes the flag under the lock. A failed write makes `stop_report` start with `("persist stop flag", ActionResult(False, err))`.

- [ ] **Step 1: Write the failing tests**

`deck/ui/tests/test_estop.py`:
```python
import datetime
import os

from runar_ui.estop import EstopFlag

T = datetime.datetime(2026, 12, 1, 21, 0, tzinfo=datetime.timezone.utc)


def test_write_since_clear(tmp_path):
    f = EstopFlag(str(tmp_path / "state" / "runar-deck" / "estop"), now=lambda: T)
    assert not f.exists() and f.since() is None
    assert f.write() is None
    assert f.exists() and f.since() == "2026-12-01T21:00:00+00:00"
    assert not os.path.exists(f.path + ".tmp")
    assert f.clear() is None and not f.exists()
    assert f.clear() is None  # already gone is fine


def test_write_failure_is_reported(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    f = EstopFlag(str(blocker / "sub" / "estop"))
    assert f.write() and not f.exists()


def test_clear_failure_is_reported(tmp_path):
    d = tmp_path / "estop"
    d.mkdir()
    (d / "x").write_text("y")  # a non-empty directory cannot be removed with os.remove
    assert EstopFlag(str(d)).clear()
```

`deck/ui/tests/test_safety_actions.py`:
```python
from test_actions import Rec

from runar_ui.actions import LEFT_SCOPE_MSG, STOP_RUNNING_MSG, Actions
from runar_ui.estop import EstopFlag
from runar_ui.snapshot import ActionResult


class PwnSpy(Rec):
    """Records whether the stop flag still existed when start_service ran."""

    def __init__(self, flag):
        super().__init__()
        self.flag = flag
        self.flag_at_start = None

    def start_service(self):
        self.calls.append("start_service")
        self.flag_at_start = self.flag.exists()
        return ActionResult(True, "started")


def test_latch_writes_flag_and_resume_clears_it_before_start(tmp_path):
    f = EstopFlag(str(tmp_path / "estop"))
    rag, pwn = Rec(), PwnSpy(f)
    a = Actions(rag, pwn, f)
    a.emergency_stop()
    assert f.exists() and a.stopped and a.stops_running == 0
    a.resume_all()
    assert pwn.flag_at_start is False
    assert not f.exists() and not a.stopped and rag.calls == ["pause", "resume"]


def test_flag_write_failure_shows_in_report_and_stop_still_runs(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn, EstopFlag(str(blocker / "sub" / "estop")))
    a.emergency_stop()
    rep = a.report()
    assert rep[0][0] == "persist stop flag" and not rep[0][1].ok
    assert [lbl for lbl, _ in rep[1:]] == ["Ragnar orchestrator stop", "bettercap wifi.recon off",
                                           "stop pwnagotchi.service"]
    assert rag.calls == ["pause"] and pwn.calls == ["recon_off", "stop_service"]


def test_flag_clear_failure_keeps_the_latch(tmp_path):
    d = tmp_path / "estop"
    d.mkdir()
    (d / "x").write_text("y")
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn, EstopFlag(str(d)))
    a.emergency_stop()
    res = a.resume_all()
    assert len(res) == 1 and not res[0].ok and res[0].message.startswith("Could not clear stop flag: ")
    assert a.stopped and "start_service" not in pwn.calls


def test_resume_refused_while_stop_steps_still_running():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    epoch = a.latch()  # steps not run yet
    assert a.stops_running == 1
    assert a.resume_all() == [ActionResult(False, STOP_RUNNING_MSG)]
    a.run_stop_steps(epoch)
    assert a.stops_running == 0
    a.resume_all()
    assert not a.stopped


def test_resume_out_of_scope_keeps_ragnar_paused():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    a.emergency_stop()
    res = a.resume_all(False, "10.0.0.5 not in 192.168.1.0/24")
    assert rag.calls == ["pause"]  # only the stop's pause; no resume
    assert "start_service" in pwn.calls
    assert res[-1] == ActionResult(False, "Ragnar stays paused: 10.0.0.5 not in 192.168.1.0/24")
    assert not a.stopped


def test_restore_from_flag(tmp_path):
    f = EstopFlag(str(tmp_path / "estop"))
    f.write()
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn, f)
    assert a.restore() is True
    assert a.stopped and a.since and a.report() == [] and a.stops_running == 0
    a.resume_all()
    assert not a.stopped and a.since is None and not f.exists()


def test_restore_without_flag(tmp_path):
    a = Actions(Rec(), Rec(), EstopFlag(str(tmp_path / "estop")))
    assert a.restore() is False and not a.stopped
    assert Actions(Rec(), Rec()).restore() is False


def test_scope_pause_works_even_when_stopped():
    rag, pwn = Rec(), Rec()
    a = Actions(rag, pwn)
    assert a.scope_pause() == [ActionResult(True, LEFT_SCOPE_MSG)]
    a.latch()
    assert a.scope_pause() == [ActionResult(True, LEFT_SCOPE_MSG)]
    bad = Actions(Rec(pause=ActionResult(False, "Ragnar pause: unreachable")), Rec())
    assert bad.scope_pause() == [ActionResult(False, "Ragnar pause: unreachable")]
```

- [ ] **Step 2: Run to confirm they fail**

Run: `cd deck/ui && .venv/bin/pytest -q tests/test_estop.py tests/test_safety_actions.py`
Expected: `ModuleNotFoundError: No module named 'runar_ui.estop'`.

- [ ] **Step 3: Implement**

`deck/ui/runar_ui/estop.py`:
```python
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
```

Replace `deck/ui/runar_ui/actions.py` with:
```python
"""Controller intents -> backend calls. Owns the emergency-stop latch.

Emergency stop only STOPS things. It never deletes data (Ragnar's kill/wipe
endpoint is never used anywhere in this package).

Threading: latch() runs on the UI thread, the stop steps on a dedicated stop
thread and everything else on the action thread. `stopped`, `stop_report`,
`epoch`, `stops_running` and the stop flag file change only under `_lock`; every
stop bumps `epoch` so a resume that was already in flight can tell that a newer
stop landed and back off."""
import threading

from .snapshot import ActionResult

BLOCKED_MSG = "Stopped: Start → Resume all"
RESUME_ABORTED_MSG = "Resume cancelled: emergency stop"
STOP_RUNNING_MSG = "Stop still running"
LEFT_SCOPE_MSG = "Left scope: Ragnar paused"

_STOP_STEPS = (
    ("Ragnar orchestrator stop", "ragnar", "pause"),
    ("bettercap wifi.recon off", "pwn", "recon_off"),
    ("stop pwnagotchi.service", "pwn", "stop_service"),
)


def _call(fn) -> ActionResult:
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - every step must run
        return ActionResult(False, f"{type(e).__name__}: {e}")


class Actions:
    def __init__(self, ragnar, pwn, flag=None):
        self._targets = {"ragnar": ragnar, "pwn": pwn}
        self.ragnar = ragnar
        self.pwn = pwn
        self.flag = flag
        self._lock = threading.Lock()
        self.stopped = False
        self.stop_report = []
        self.epoch = 0
        self.stops_running = 0
        self.since = None  # set when STOPPED was restored from the flag file at start-up

    def _blocked(self):
        return [ActionResult(False, BLOCKED_MSG)] if self.stopped else None

    def toggle_ragnar(self, automation_enabled: bool):
        if (b := self._blocked()):
            return b
        return [_call(self.ragnar.pause if automation_enabled else self.ragnar.resume)]

    def toggle_pwn(self, recon_running):
        if (b := self._blocked()):
            return b
        if recon_running is None:
            return [ActionResult(False, "Pwnagotchi not running")]
        return [_call(self.pwn.recon_off if recon_running else self.pwn.recon_on)]

    def scan(self):
        if (b := self._blocked()):
            return b
        return [_call(self.ragnar.scan)]

    def restart_pwn(self):
        if (b := self._blocked()):
            return b
        return [_call(self.pwn.restart_service)]

    def scope_pause(self):
        """Pause Ragnar because the Deck is out of scope. Never blocked: pausing is always safe."""
        r = _call(self.ragnar.pause)
        return [ActionResult(r.ok, LEFT_SCOPE_MSG if r.ok else r.message)]

    # ---- emergency stop ------------------------------------------------
    def latch(self) -> int:
        """Latch STOPPED at once and write the stop flag. Returns the new stop epoch."""
        with self._lock:
            err = self.flag.write() if self.flag else None
            self.stopped = True
            self.since = None
            self.stop_report = [("persist stop flag", ActionResult(False, err))] if err else []
            self.epoch += 1
            self.stops_running += 1
            return self.epoch

    def restore(self) -> bool:
        """At start-up: latch STOPPED again if the flag survived (UI restart, reboot)."""
        if not (self.flag and self.flag.exists()):
            return False
        with self._lock:
            self.stopped = True
            self.since = self.flag.since() or "unknown"
            self.stop_report = []
            self.epoch += 1
        return True

    def report(self) -> list:
        with self._lock:
            return list(self.stop_report)

    def run_stop_steps(self, epoch=None):
        """Run EVERY stop step even if earlier ones fail. Writes the banner report
        only while `epoch` is still the latest stop."""
        results = []
        try:
            for label, target, method in _STOP_STEPS:
                res = _call(getattr(self._targets[target], method))
                with self._lock:
                    if epoch is None or epoch == self.epoch:
                        self.stop_report = self.stop_report + [(label, res)]
                results.append(res)
        finally:
            with self._lock:
                if self.stops_running > 0:
                    self.stops_running -= 1
        return results

    def emergency_stop(self):
        return self.run_stop_steps(self.latch())

    def sweep(self, epoch: int):
        """Re-apply the stop from the action queue, so an action that passed its
        _blocked() check before the latch cannot leave things running."""
        with self._lock:
            if not self.stopped or epoch != self.epoch:
                return []
        return [_call(self.ragnar.pause), _call(self.pwn.recon_off)]

    def resume_all(self, ragnar_allowed: bool = True, scope_reason: str = ""):
        with self._lock:
            if not self.stopped:
                return []
            if self.stops_running:
                return [ActionResult(False, STOP_RUNNING_MSG)]
            epoch = self.epoch
            err = self.flag.clear() if self.flag else None  # before start: ExecCondition checks it
            if err:
                return [ActionResult(False, f"Could not clear stop flag: {err}")]
        results = [_call(self.pwn.start_service)]
        with self._lock:
            if epoch != self.epoch:
                return results + [ActionResult(False, RESUME_ABORTED_MSG)]
        if ragnar_allowed:
            results.append(_call(self.ragnar.resume))
        else:
            results.append(ActionResult(False, f"Ragnar stays paused: {scope_reason}"))
        with self._lock:
            if epoch != self.epoch:
                return results + [ActionResult(False, RESUME_ABORTED_MSG)]
            self.stopped = False
            self.since = None
            self.stop_report = []
        return results
```

- [ ] **Step 4: Run the tests**

Run: `cd deck/ui && .venv/bin/pytest -q -W error tests/test_estop.py tests/test_safety_actions.py tests/test_actions.py tests/test_app.py`, then run the full suite.
Expected: all pass. The existing tests still pass because `flag` defaults to None and `resume_all()` keeps its old defaults.

- [ ] **Step 5: Commit**

```bash
git add deck/ui/runar_ui/estop.py deck/ui/runar_ui/actions.py deck/ui/tests/test_estop.py deck/ui/tests/test_safety_actions.py
git commit -m "deck/ui: persistent stop flag; resume refused while a stop runs; scope-aware resume

Co-Authored-By: <your model trailer>"
```

---

### Task 4: App wiring (scope gate, scope guard, resume guard, quit pause, start-up restore)

**Files:**
- Modify: `deck/ui/runar_ui/ragnar.py` (`pause_quick`, `_post` timeout)
- Modify: `deck/ui/runar_ui/model.py` (three new fields)
- Modify: `deck/ui/runar_ui/app.py`
- Test: `deck/ui/tests/test_app_scope.py`

**Interfaces:**
- Consumes:
  - `Scope` and `ScopeClient` (Task 2);
  - `EstopFlag` (Task 3);
  - `Actions.restore()`, `.scope_pause()`, `.resume_all(ragnar_allowed, scope_reason)`, `.stops_running` and `.since` (Task 3);
  - `STOP_RUNNING_MSG` (Task 3).
- Produces:
  - `RagnarClient.pause_quick() -> ActionResult` and `QUIT_TIMEOUT = (2.0, 3.0)` in ragnar.py;
  - new `ViewModel` fields with defaults: `scope: Scope | None = None`, `stop_since: str | None = None`, `menu_disabled: list = []`;
  - the `App` keyword argument `scope_poller=None`;
  - `App.scope(now) -> Scope`, `App.stop_running() -> bool` and `App.ragnar_seen_running: bool`;
  - the module function `quit_pause(app) -> ActionResult | None`;
  - the constants `SCOPE_NOT_RUNNING = "scope check not running"` and `SCOPE_REPAUSE_SECONDS = 15.0`.

- [ ] **Step 1: Write the failing test**

`deck/ui/tests/test_app_scope.py`:
```python
from concurrent.futures import Future

from fakes import FakeHttp, FakeResp, SyncExecutor
from test_app import FakeInhibitor, FakePoller, Rec

from runar_ui.actions import LEFT_SCOPE_MSG, STOP_RUNNING_MSG, Actions
from runar_ui.app import MENU_RESUME, SCOPE_NOT_RUNNING, App, quit_pause
from runar_ui.config import load
from runar_ui.dev import samples
from runar_ui.estop import EstopFlag
from runar_ui.intents import Intent
from runar_ui.ragnar import RagnarClient, parse_status
from runar_ui.scope import Scope
from runar_ui.snapshot import PwnState, Snapshot

OUT_REASON = "10.0.0.5 not in 192.168.1.0/24"


def scope_snap(in_scope, at=100.0):
    sc = Scope(in_scope, "HomeLab", ("192.168.1.50",) if in_scope else ("10.0.0.5",),
               "HomeLab" if in_scope else None, "in scope: HomeLab" if in_scope else OUT_REASON)
    return Snapshot(True, sc, None, at)


def ragnar_snap(automation, at=100.0):
    return Snapshot(True, parse_status({**samples.RAGNAR_STATUS, "automation_enabled": automation}), None, at)


class NeverExecutor:
    """A stop executor whose work never finishes (a long systemctl stop)."""

    def submit(self, fn, *args):
        return Future()


def mk(automation=False, in_scope=True, flag=None, scope_poller="default", stop_executor=None):
    rag, pwn = Rec(), Rec()
    rp = FakePoller(ragnar_snap(automation))
    pp = FakePoller(Snapshot(True, PwnState(b"F", 3, True, 4, "x.pcap", 5.0, ("x.pcap",), ()), None, 100.0))
    sp = FakePoller(scope_snap(in_scope)) if scope_poller == "default" else scope_poller
    actions = Actions(rag, pwn, flag)
    app = App(load({}), rag, rp, pp, actions, FakeInhibitor(), SyncExecutor(),
              stop_executor or SyncExecutor(), open_url=lambda u: True, battery_fn=lambda: 81,
              scope_poller=sp)
    return app, rag, pwn, rp, sp


def toasts(app):
    return [m for m, ok, _ in app.toasts]


def test_resume_blocked_out_of_scope():
    app, rag, *_ = mk(automation=False, in_scope=False)
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert rag.calls == []
    assert toasts(app) == [f"Out of scope: {OUT_REASON}"]


def test_resume_allowed_in_scope():
    app, rag, *_ = mk(automation=False, in_scope=True)
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert rag.calls == ["resume"]


def test_pause_always_allowed_out_of_scope():
    app, rag, *_ = mk(automation=True, in_scope=False)
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert rag.calls == ["pause"]


def test_no_or_stale_scope_poller_is_out_of_scope():
    app, rag, *_ = mk(scope_poller=None)
    assert app.scope(100.0).reason == SCOPE_NOT_RUNNING and not app.scope(100.0).in_scope
    app, rag, *_ = mk(scope_poller=FakePoller(scope_snap(True, at=80.0)))
    assert not app.scope(100.0).in_scope  # 20 s old: offline
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert rag.calls == []


def test_scope_guard_pauses_once_and_rearms():
    app, rag, pwn, rp, sp = mk(automation=True, in_scope=False)
    app.update(100.0)
    assert rag.calls == ["pause"]
    rp.snap = ragnar_snap(True, at=101.0)
    sp.snap = scope_snap(False, at=101.0)
    app.update(101.0)  # the pause's toast is harvested on the next frame
    assert rag.calls == ["pause"]  # no repeat while the pause takes effect
    assert LEFT_SCOPE_MSG in toasts(app)
    rp.snap = ragnar_snap(True, at=115.5)
    sp.snap = scope_snap(False, at=115.5)
    app.update(115.5)
    assert rag.calls == ["pause", "pause"]  # retry after 15 s: still running
    rp.snap = ragnar_snap(False, at=116.0)
    app.update(116.0)  # seen paused: re-armed
    rp.snap = ragnar_snap(True, at=117.0)  # started again from the dashboard
    sp.snap = scope_snap(False, at=117.0)
    app.update(117.0)
    assert rag.calls == ["pause", "pause", "pause"]


def test_scope_guard_quiet_in_scope():
    app, rag, *_ = mk(automation=True, in_scope=True)
    app.update(100.0)
    assert rag.calls == []
    assert app.ragnar_seen_running is True


def test_resume_all_out_of_scope_keeps_ragnar_paused():
    app, rag, pwn, *_ = mk(automation=False, in_scope=False)
    app.handle(Intent.EMERGENCY_STOP, 100.0)
    app.handle(Intent.MENU, 100.0)
    assert app.menu_items()[0] == MENU_RESUME
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    app.update(100.0)
    assert "resume" not in rag.calls and "start_service" in pwn.calls
    assert f"Ragnar stays paused: {OUT_REASON}" in toasts(app)
    assert not app.actions.stopped


def test_resume_all_refused_while_stop_running():
    app, rag, pwn, *_ = mk(stop_executor=NeverExecutor())
    app.handle(Intent.EMERGENCY_STOP, 100.0)
    assert app.stop_running()
    app.handle(Intent.MENU, 100.0)
    assert app.view_model(100.0).menu_disabled == [MENU_RESUME]
    app.handle(Intent.TOGGLE_RAGNAR, 100.0)
    assert STOP_RUNNING_MSG in toasts(app)
    assert "start_service" not in pwn.calls and app.actions.stopped


def test_view_model_carries_scope_and_restored_stop(tmp_path):
    f = EstopFlag(str(tmp_path / "estop"))
    f.write()
    app, *_ = mk(flag=f)
    assert app.actions.restore()
    vm = app.view_model(100.0)
    assert vm.scope.in_scope and vm.stopped and vm.stop_since == f.since() and vm.menu_disabled == []


def test_quit_pause_only_if_ragnar_was_seen_running():
    app, rag, *_ = mk(automation=False)
    app.update(100.0)
    assert quit_pause(app) is None and rag.calls == []
    app, rag, *_ = mk(automation=True, in_scope=True)
    app.update(100.0)
    quit_pause(app)
    assert rag.calls == ["pause_quick"]


def test_pause_quick_uses_short_timeout():
    b = "http://127.0.0.1:8000"
    http = FakeHttp().on("POST", b + "/api/automation/orchestrator/stop", FakeResp(200, {"success": True}))
    r = RagnarClient(load({}), http=http).pause_quick()
    assert r.ok and http.calls[-1][2]["timeout"] == (2.0, 3.0)
```

- [ ] **Step 2: Run to confirm it fails**

Run: `cd deck/ui && .venv/bin/pytest -q tests/test_app_scope.py`
Expected: `ImportError: cannot import name 'SCOPE_NOT_RUNNING'` (or `quit_pause`).

- [ ] **Step 3: Implement `ragnar.py` and `model.py`**

In `deck/ui/runar_ui/ragnar.py`:
- Add the module constant `QUIT_TIMEOUT = (2.0, 3.0)` next to the existing module constants. Don't remove anything.
- Add this method right after `pause()`:
```python
    def pause_quick(self) -> ActionResult:
        """Pause with a short read timeout, for quitting (the window is already closed)."""
        return self._post("/api/automation/orchestrator/stop", "pause", timeout=QUIT_TIMEOUT)
```
- Change `_post`'s signature and its POST line so they read:
```python
    def _post(self, path: str, what: str, timeout=None) -> ActionResult:
        try:
            r = self.http.post(self.base + path, json={}, timeout=timeout or self.action_timeout)
```
  Leave the rest of `_post` unchanged.

In `deck/ui/runar_ui/model.py`, add `from .scope import Scope` to the imports, and append these fields at the end of `ViewModel`, after `clock_text`:
```python
    scope: Optional[Scope] = None
    stop_since: Optional[str] = None
    menu_disabled: list = field(default_factory=list)
```

- [ ] **Step 4: Implement `app.py`**

Make these edits to `deck/ui/runar_ui/app.py`:

**(a) Imports and constants.** Change `from .actions import Actions` to:
```python
from .actions import STOP_RUNNING_MSG, Actions
```
add `from .scope import Scope` after the `.model` import, and after `STOP_GRACE_SECONDS = 5.0` add:
```python
SCOPE_NOT_RUNNING = "scope check not running"
SCOPE_REPAUSE_SECONDS = 15.0
```

**(b) Constructor.** Change the `App.__init__` signature to:
```python
    def __init__(self, cfg, ragnar, ragnar_poller, pwn_poller, actions, inhibitor, executor,
                 stop_executor, open_url=open_url_default, battery_fn=read_battery, scope_poller=None):
```
and add at the end of `__init__`:
```python
        self.scope_poller = scope_poller
        self.ragnar_seen_running = False
        self._scope_paused_at = None  # monotonic time of the last out-of-scope pause; None = armed
```

**(c) New methods.** Add these directly after the `_fresh` method:
```python
    def scope(self, now) -> Scope:
        """The latest scope check; missing or stale (offline) counts as out of scope."""
        if self.scope_poller is None:
            return Scope(False, None, (), None, SCOPE_NOT_RUNNING)
        snap = self.scope_poller.latest()
        if snap.data is None or self._fresh(snap, now) is Freshness.OFFLINE:
            return Scope(False, None, (), None, SCOPE_NOT_RUNNING)
        return snap.data

    def stop_running(self) -> bool:
        return any(not f.done() for f in self.stop_futures) or self.actions.stops_running > 0

    def _scope_guard(self, now, r_running):
        """Pause Ragnar whenever it is seen running out of scope (left the network, or
        started from Ragnar's own dashboard). Re-arms once Ragnar is seen paused or the
        Deck is back in scope; retries every SCOPE_REPAUSE_SECONDS while it still runs."""
        if not r_running or self.scope(now).in_scope:
            self._scope_paused_at = None
            return
        if self._scope_paused_at is None or now - self._scope_paused_at >= SCOPE_REPAUSE_SECONDS:
            self._scope_paused_at = now
            self._submit(self.actions.scope_pause)
```

**(d) The A button.** In `handle`, replace the `TOGGLE_RAGNAR` branch:
```python
        elif intent is Intent.TOGGLE_RAGNAR:
            d = self.ragnar_poller.latest().data
            self._submit(self.actions.toggle_ragnar, bool(d and d.automation_enabled))
```
with:
```python
        elif intent is Intent.TOGGLE_RAGNAR:
            d = self.ragnar_poller.latest().data
            running = bool(d and d.automation_enabled)
            if not running and not self.actions.stopped:
                sc = self.scope(now)
                if not sc.in_scope:
                    self._toast(f"Out of scope: {sc.reason}", False, now)
                    return
            self._submit(self.actions.toggle_ragnar, running)
```

**(e) The Resume all menu item.** In `_handle_menu`, replace:
```python
            if choice == MENU_RESUME:
                if self.actions.stopped:  # re-check: never resume something that is not stopped
                    self._submit(self.actions.resume_all)
```
with:
```python
            if choice == MENU_RESUME:
                if self.stop_running():
                    self._toast(STOP_RUNNING_MSG, False, now)
                elif self.actions.stopped:  # re-check: never resume something that is not stopped
                    sc = self.scope(now)
                    self._submit(self.actions.resume_all, sc.in_scope, sc.reason)
```

**(f) The scope guard in `update`.** In `update`, replace:
```python
        active = (r_alive and rs.data is not None and rs.data.automation_enabled) or \
                 (p_alive and ps.data is not None and bool(ps.data.recon_running))
        self.inhibitor.set(active)
```
with:
```python
        r_running = bool(r_alive and rs.data is not None and rs.data.automation_enabled)
        if r_running:
            self.ragnar_seen_running = True
        self._scope_guard(now, r_running)
        active = r_running or (p_alive and ps.data is not None and bool(ps.data.recon_running))
        self.inhibitor.set(active)
```

**(g) The view model.** In `view_model`, add these three keyword arguments to the `ViewModel(...)` call, after `clock_text=clock_text,`:
```python
            scope=self.scope(now),
            stop_since=self.actions.since,
            menu_disabled=[MENU_RESUME] if self.menu_open and self.stop_running() else [],
```

**(h) `quit_pause`.** Add this module function directly after `shutdown_workers`:
```python
def quit_pause(app):
    """On quit Ragnar never keeps running unattended: one quick pause (about 3 s max)
    if Ragnar was seen running this session. Returns its result, or None if skipped."""
    if not app.ragnar_seen_running:
        return None
    try:
        return app.ragnar.pause_quick()
    except Exception as e:  # noqa: BLE001 - quitting must not crash
        return ActionResult(False, f"{type(e).__name__}: {e}")
```

**(i) Wiring in `main()`.** Add these imports alongside the others inside `main()`:
```python
    from .estop import EstopFlag
    from .scope import ScopeClient
```
replace:
```python
    app = App(cfg, ragnar, rpoll, ppoll, Actions(ragnar, pwn), inhibitor, executor, stop_executor)
```
with:
```python
    actions = Actions(ragnar, pwn, EstopFlag(cfg.estop_flag))
    actions.restore()  # a stop survives a UI restart or reboot
    spoll = Poller(ScopeClient(cfg).fetch, cfg.scope_interval, name="scope-poll")
    app = App(cfg, ragnar, rpoll, ppoll, actions, inhibitor, executor, stop_executor, scope_poller=spoll)
```
replace:
```python
    rpoll.start()
    ppoll.start()
```
with:
```python
    rpoll.start()
    ppoll.start()
    spoll.start()
```
and replace the `finally:` block with:
```python
    finally:
        pygame.quit()  # close the window first; the rest may take a few seconds
        quit_pause(app)
        rpoll.stop()
        ppoll.stop()
        spoll.stop()
        inhibitor.close()
        shutdown_workers(executor, stop_executor, app.stop_futures)
```

- [ ] **Step 5: Run the tests and a smoke run**

Run: `cd deck/ui && .venv/bin/pytest -q -W error tests/test_app_scope.py`, then run the full suite.
Expected: all pass.

Then run the smoke test, from `deck/ui`:
```bash
SDL_VIDEODRIVER=dummy RUNAR_WINDOWED=1 RUNAR_RAGNAR_URL=http://127.0.0.1:1 RUNAR_PWN_URL=http://127.0.0.1:1 RUNAR_BETTERCAP_URL=http://127.0.0.1:1 RUNAR_PWN_DIR=/tmp/none RUNAR_SCOPE_FILE=/tmp/none/scope.json RUNAR_ESTOP_FLAG=/tmp/runar-smoke-estop timeout 5 .venv/bin/runar-deck; echo exit=$?
```
Expected: no traceback, and `exit=124`.

- [ ] **Step 6: Commit**

```bash
git add deck/ui/runar_ui/ragnar.py deck/ui/runar_ui/model.py deck/ui/runar_ui/app.py deck/ui/tests/test_app_scope.py
git commit -m "deck/ui: scope gate on resume, out-of-scope auto-pause, quit pauses Ragnar, stop restored at start

Co-Authored-By: <your model trailer>"
```

---

### Task 5: Views (scope in the bar and panel, greyed menu item, STILL ACTIVE banner)

**Files:**
- Modify: `deck/ui/runar_ui/views.py`
- Test: `deck/ui/tests/test_views_scope.py`

**Interfaces:**
- Consumes: `ViewModel.scope`, `.stop_since` and `.menu_disabled` (Task 4); `Scope` (Task 2).
- Produces:
  - `ragnar_scope_label(scope) -> (str, color)`;
  - `ragnar_scope_hint(scope) -> str | None`, truncated to 55 characters with `...`;
  - `stopped_title(vm) -> str`;
  - `since_text(since) -> str`, for example `"since 2026-12-01 21:00"`.

- [ ] **Step 1: Write the failing test**

`deck/ui/tests/test_views_scope.py`:
```python
from dataclasses import replace

import pygame
from test_views import assets, base_vm, has_color, render  # noqa: F401 (assets is a fixture)

from runar_ui.config import PALETTE
from runar_ui.scope import Scope
from runar_ui.snapshot import ActionResult
from runar_ui.views import BAR_Y, ragnar_scope_hint, ragnar_scope_label, since_text, stopped_title

IN = Scope(True, "HomeLab", ("192.168.1.50",), "HomeLab", "in scope: HomeLab")
OUT = Scope(False, "CoffeeShop", ("10.0.0.5",), None, "CoffeeShop not in scope list")
MISSING = Scope(False, "HomeLab", (), None, "scope file missing: ~/runar-deck/scope.json", "missing")
BROKEN = Scope(False, "HomeLab", (), None, "scope file broken: x", "broken")
NOWIFI = Scope(False, None, (), None, "no Wi-Fi")


def test_labels():
    assert ragnar_scope_label(IN) == ("RAGNAR IN SCOPE: HomeLab", PALETTE["green"])
    assert ragnar_scope_label(OUT) == ("RAGNAR OUT OF SCOPE (CoffeeShop)", PALETTE["red"])
    assert ragnar_scope_label(NOWIFI) == ("RAGNAR OUT OF SCOPE (no Wi-Fi)", PALETTE["red"])
    assert ragnar_scope_label(MISSING) == ("SCOPE FILE MISSING", PALETTE["red"])
    assert ragnar_scope_label(BROKEN) == ("SCOPE FILE BROKEN", PALETTE["red"])
    assert ragnar_scope_label(None) == ("RAGNAR OUT OF SCOPE (no check)", PALETTE["red"])


def test_hints():
    assert ragnar_scope_hint(IN) is None and ragnar_scope_hint(None) is None
    assert ragnar_scope_hint(OUT) == "scope: CoffeeShop not in scope list"
    assert ragnar_scope_hint(MISSING) == "edit ~/runar-deck/scope.json (Desktop Mode)"
    assert ragnar_scope_hint(BROKEN) == "edit ~/runar-deck/scope.json (Desktop Mode)"
    long = replace(OUT, reason="1.2.3.4 not in " + ", ".join(f"10.{i}.0.0/16" for i in range(10)))
    h = ragnar_scope_hint(long)
    assert len(h) == 55 and h.endswith("...")


def test_stopped_title_and_since():
    assert stopped_title(base_vm(stopped=True, stop_report=[], stop_since="2026-12-01T21:00:00+00:00")) == \
        "EMERGENCY STOP: STILL ACTIVE"
    rep = [("Ragnar orchestrator stop", ActionResult(True, "done"))]
    assert stopped_title(base_vm(stopped=True, stop_report=rep)) == "EMERGENCY STOP: ALL STOPPED"
    assert stopped_title(base_vm(stopped=True, stop_report=[])) == "EMERGENCY STOP: ALL STOPPED"
    assert since_text("2026-12-01T21:00:00+00:00") == "since 2026-12-01 21:00"


def test_bar_colour_follows_scope(assets):  # noqa: F811
    region = (16, BAR_Y + 50, 420, BAR_Y + 70)
    out = render(base_vm(scope=OUT), assets, "scope_out")
    assert has_color(out, region, PALETTE["red"])
    inn = render(base_vm(scope=IN), assets, "scope_in")
    assert has_color(inn, region, PALETTE["green"]) and not has_color(inn, region, PALETTE["red"])


def test_disabled_menu_item_is_muted(assets):  # noqa: F811
    items = ["Resume all", "Open Ragnar dashboard", "Restart pwnagotchi", "Quit"]
    surf = render(base_vm(stopped=True, menu_open=True, menu_items=items, menu_index=1,
                          menu_disabled=["Resume all"]), assets, "menu_disabled")
    assert has_color(surf, (420, 290, 760, 322), PALETTE["muted"])


def test_still_active_banner_renders(assets):  # noqa: F811
    surf = render(base_vm(stopped=True, stop_report=[], stop_since="2026-12-01T21:00:00+00:00", scope=MISSING),
                  assets, "still_active")
    assert has_color(surf, (0, 52, 1280, 280), PALETTE["red"])
    assert isinstance(surf, pygame.Surface)
```

- [ ] **Step 2: Run to confirm it fails**

Run: `cd deck/ui && .venv/bin/pytest -q tests/test_views_scope.py`
Expected: `ImportError: cannot import name 'ragnar_scope_hint'`.

- [ ] **Step 3: Implement in `views.py`**

**(a) New helpers.** Add them directly after the existing `scope_label` function:
```python
HINT_MAX = 55


def ragnar_scope_label(scope):
    if scope is None:
        return "RAGNAR OUT OF SCOPE (no check)", P["red"]
    if scope.file_state == "missing":
        return "SCOPE FILE MISSING", P["red"]
    if scope.file_state == "broken":
        return "SCOPE FILE BROKEN", P["red"]
    if scope.in_scope:
        return f"RAGNAR IN SCOPE: {scope.matched}", P["green"]
    return f"RAGNAR OUT OF SCOPE ({scope.ssid or 'no Wi-Fi'})", P["red"]


def ragnar_scope_hint(scope):
    if scope is None or scope.in_scope:
        return None
    if scope.file_state in ("missing", "broken"):
        return "edit ~/runar-deck/scope.json (Desktop Mode)"
    hint = f"scope: {scope.reason}"
    return hint if len(hint) <= HINT_MAX else hint[:HINT_MAX - 3] + "..."


def since_text(since):
    return "since " + since[:16].replace("T", " ")


def stopped_title(vm):
    if vm.stop_since and not vm.stop_report:
        return "EMERGENCY STOP: STILL ACTIVE"
    return "EMERGENCY STOP: ALL STOPPED"
```

**(b) Ragnar panel.** In `draw_ragnar_panel`, insert directly *before* the line `    fresh_note(surf, assets, rect, vm.ragnar_fresh, vm.ragnar_error, vm.ragnar_age, "Ragnar unreachable (:8000)")`:
```python
    hint = ragnar_scope_hint(vm.scope)
    if hint:
        text(surf, assets, hint, (status_x, status_y + 124), 18, P["muted"])
```

**(c) Bottom bar.** In `draw_bar`, replace the line:
```python
    x = text(surf, assets, "RAGNAR UNSCOPED", (16, y), 18, P["amber"]).right + 24
```
with:
```python
    label, color = ragnar_scope_label(vm.scope)
    x = text(surf, assets, label, (16, y), 18, color).right + 24
```

**(d) Stopped banner.** In `draw_stopped_banner`, replace:
```python
    text(surf, assets, "EMERGENCY STOP: ALL STOPPED", (W // 2, TITLE_H + 40), 32, P["red"], "center")
    if not vm.stop_report:
        text(surf, assets, "stopping ...", (80, TITLE_H + 80), 20, P["text"])
```
with:
```python
    text(surf, assets, stopped_title(vm), (W // 2, TITLE_H + 40), 32, P["red"], "center")
    if not vm.stop_report:
        line = since_text(vm.stop_since) if vm.stop_since else "stopping ..."
        text(surf, assets, line, (80, TITLE_H + 80), 20, P["text"])
```

**(e) Menu.** In `draw_menu`, replace:
```python
        text(surf, assets, item, (row.x + 16, row.y + 12), 24, P["green"] if sel else P["text"])
```
with:
```python
        disabled = item in vm.menu_disabled
        label = f"{item} (stop running)" if disabled else item
        color = P["muted"] if disabled else (P["green"] if sel else P["text"])
        text(surf, assets, label, (row.x + 16, row.y + 12), 24, color)
```

- [ ] **Step 4: Run the tests and look at the renders**

Run: `cd deck/ui && .venv/bin/pytest -q -W error tests/test_views_scope.py tests/test_views.py`, then run the full suite.
Expected: all pass. Then view these with the Read tool:
- `deck/ui/tests/out/scope_out.png`
- `scope_in.png`
- `still_active.png`
- `menu_disabled.png`

Check that the bar label isn't overlapping the pwn label, that the hint line sits inside the Ragnar panel above the fresh note, and that the banner reads correctly. Adjust only the y offsets if something overlaps.

- [ ] **Step 5: Commit**

```bash
git add deck/ui/runar_ui/views.py deck/ui/tests/test_views_scope.py
git commit -m "deck/ui: scope in the bar and Ragnar panel; greyed Resume while stopping; STILL ACTIVE banner

Co-Authored-By: <your model trailer>"
```

---

### Task 6: Dev fakes for scope (`--ssid` / `--ip`)

**Files:**
- Modify: `deck/ui/runar_ui/dev/fake_backends.py`
- Test: `deck/ui/tests/test_fake_scope.py`

**Interfaces:**
- Consumes: `load_scope`, `check`, `current_link` and `Link` (Task 2).
- Produces: `make_net_fakes(base: str, ssid: str, ip: str) -> dict`, with keys `bin`, `scope_file` and `estop_flag`. It writes:
  - executable `iw` and `ip` scripts into `<base>/bin`;
  - `<base>/scope.json`, listing HomeLab 192.168.1.0/24;
  - nothing at the estop path itself.
  The CLI gains `--ssid` (default `HomeLab`; `""` means not connected) and `--ip` (default `192.168.1.50`; `""` means no address).

- [ ] **Step 1: Write the failing test**

`deck/ui/tests/test_fake_scope.py`:
```python
import os
import subprocess

from runar_ui.dev.fake_backends import make_net_fakes
from runar_ui.scope import Link, check, current_link, load_scope


def runner(bin_dir):
    def run(argv, **kw):
        return subprocess.run([os.path.join(bin_dir, argv[0])] + argv[1:], **kw)
    return run


def test_in_scope_by_default(tmp_path):
    f = make_net_fakes(str(tmp_path), "HomeLab", "192.168.1.50")
    link = current_link("wlan0", runner(f["bin"]))
    assert link == Link("HomeLab", ("192.168.1.50",))
    assert check(load_scope(f["scope_file"]), link).in_scope
    assert not os.path.exists(f["estop_flag"])
    assert f["estop_flag"].startswith(str(tmp_path))


def test_out_of_scope_ip(tmp_path):
    f = make_net_fakes(str(tmp_path), "HomeLab", "10.0.0.5")
    s = check(load_scope(f["scope_file"]), current_link("wlan0", runner(f["bin"])))
    assert not s.in_scope and s.reason == "10.0.0.5 not in 192.168.1.0/24"


def test_not_connected(tmp_path):
    f = make_net_fakes(str(tmp_path), "", "")
    assert current_link("wlan0", runner(f["bin"])) == Link(None, ())


def test_ssid_with_quote_is_safe(tmp_path):
    f = make_net_fakes(str(tmp_path), "Bob's Lab", "192.168.1.9")
    assert current_link("wlan0", runner(f["bin"])).ssid == "Bob's Lab"
```

- [ ] **Step 2: Run to confirm it fails**

Run: `cd deck/ui && .venv/bin/pytest -q tests/test_fake_scope.py`
Expected: `ImportError: cannot import name 'make_net_fakes'`.

- [ ] **Step 3: Implement**

In `deck/ui/runar_ui/dev/fake_backends.py`:

**(a) Imports and docstring.** Add `import shlex` to the imports. Add this to the module docstring's usage line: ` [--ssid NAME] [--ip ADDR]`.

**(b) The helper.** Add this function directly after `make_pwn_dir`:
```python
def make_net_fakes(base, ssid, ip):
    """Fake `iw`/`ip` for the scope check, plus a matching scope.json (HomeLab,
    192.168.1.0/24) and a private stop-flag path. Put `bin` first on PATH."""
    bin_dir = os.path.join(base, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    if ssid:
        iw = ("#!/bin/sh\nprintf 'Connected to aa:bb:cc:00:00:01 (on wlan0)\\n\\tSSID: %s\\n\\tfreq: 2437\\n' "
              + shlex.quote(ssid) + "\n")
    else:
        iw = "#!/bin/sh\necho 'Not connected.'\n"
    addr = [{"ifname": "wlan0", "addr_info": [{"family": "inet", "local": ip, "prefixlen": 24}]}] if ip else []
    ip_sh = "#!/bin/sh\ncat <<'EOF'\n" + json.dumps(addr) + "\nEOF\n"
    for name, body in (("iw", iw), ("ip", ip_sh)):
        p = os.path.join(bin_dir, name)
        with open(p, "w") as f:
            f.write(body)
        os.chmod(p, 0o755)
    scope_file = os.path.join(base, "scope.json")
    with open(scope_file, "w") as f:
        json.dump({"networks": [{"ssid": "HomeLab", "cidrs": ["192.168.1.0/24"]}]}, f)
    return {"bin": bin_dir, "scope_file": scope_file, "estop_flag": os.path.join(base, "state", "estop")}
```

**(c) `main()`.** Add two arguments after `--scoped`:
```python
    ap.add_argument("--ssid", default="HomeLab", help='fake Wi-Fi name ("" = not connected)')
    ap.add_argument("--ip", default="192.168.1.50", help='fake wlan0 IPv4 ("" = none); 10.0.0.5 = out of scope')
```
replace:
```python
    pwn_dir = make_pwn_dir(tempfile.mkdtemp(prefix="runar-fake-"), a.scoped)
```
with:
```python
    base = tempfile.mkdtemp(prefix="runar-fake-")
    pwn_dir = make_pwn_dir(base, a.scoped)
    net = make_net_fakes(base, a.ssid, a.ip)
```
and replace the `print(f"  env RUNAR_RAGNAR_URL=...` statement (the three f-string lines) with:
```python
    print(f"  env PATH={net['bin']}:$PATH RUNAR_RAGNAR_URL=http://127.0.0.1:18000 "
          f"RUNAR_PWN_URL=http://127.0.0.1:18080 RUNAR_BETTERCAP_URL=http://127.0.0.1:18081 "
          f"RUNAR_PWN_DIR={pwn_dir} RUNAR_SCOPE_FILE={net['scope_file']} "
          f"RUNAR_ESTOP_FLAG={net['estop_flag']} RUNAR_WINDOWED=1 .venv/bin/runar-deck\n", flush=True)
```

- [ ] **Step 4: Run the tests**

Run: `cd deck/ui && .venv/bin/pytest -q -W error tests/test_fake_scope.py tests/test_fake_backends.py`, then run the full suite.
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add deck/ui/runar_ui/dev/fake_backends.py deck/ui/tests/test_fake_scope.py
git commit -m "deck/ui: dev fakes can play in or out of scope (--ssid/--ip)

Co-Authored-By: <your model trailer>"
```

---

### Task 7: Final check and bookkeeping

**Files:**
- Modify: `/home/norfolkhacker/runar-deck/PLAN.md` (outside git)
- Modify: `deck/docs/2026-12-01-deck-safety-design.md` (status line)

- [ ] **Step 1: Run the full suite and the no-wipe grep**

Run: `cd deck/ui && .venv/bin/pytest -q -W error`. Expected: everything passes.
Then run: `grep -rn "api/kill" deck --include=*.py | grep -v tests/`. Expected: no output.

- [ ] **Step 2: Laptop smoke test, in and out of scope**

Start the fakes in the background: `cd deck/ui && .venv/bin/python -m runar_ui.dev.fake_backends --ip 10.0.0.5 > /tmp/claude-1000/fake.out 2>&1 &`, and note its PID. Wait 2 s, then read the `env ...` line from `/tmp/claude-1000/fake.out`. Run that line with `SDL_VIDEODRIVER=dummy` added and `timeout 6` before `.venv/bin/runar-deck`. Expected: `exit=124` and no traceback. Then kill the fakes by PID.

- [ ] **Step 3: Update PLAN.md Phase 4**

In `/home/norfolkhacker/runar-deck/PLAN.md` Phase 4:
- Tick the scope-lock item and the "Brute-force and file-stealing actions off by default" item, adding `*(built 2026-12-01 as Phase 4a, laptop-tested)*`.
- Tick the follow-up items "Re-plugging the USB adapter restarts pwnagotchi…" and "Follow-up: refuse 'Resume all' while emergency-stop steps are still running", adding `*(fixed in 4a)*`.
- Add this sub-bullet under Phase 4:
  `**4a on-Deck checks:** create ~/runar-deck/scope.json from deck/config/scope.example.json; leave the network and watch Ragnar pause; reboot and confirm Ragnar is paused and the bar is right; emergency stop, re-plug the AC1L, and check systemctl status pwnagotchi shows the condition failed; Resume all brings it back; confirm iw is installed on SteamOS.`
- Leave the 4b items (battery, Export loot, install.sh) unticked.

- [ ] **Step 4: Update the spec status and commit**

```bash
sed -i 's/^\*\*Date:\*\* 2026-12-01 · \*\*Status:\*\* approved in chat, awaiting spec review/**Date:** 2026-12-01 · **Status:** implemented (laptop-tested; Deck check pending)/' deck/docs/2026-12-01-deck-safety-design.md
git add deck/docs/2026-12-01-deck-safety-design.md
git commit -m "deck: mark Phase 4a safety design implemented

Co-Authored-By: <your model trailer>"
```
