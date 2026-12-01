"""Ragnar scope lock: is the Deck's Wi-Fi a network the user listed in scope.json?

In scope = wlan0's SSID is listed (exact, case-sensitive) AND one of its IPv4
addresses is inside one of the CIDRs listed for that same SSID AND no IPv4
default route leaves through another interface (a docked Ethernet would route
Ragnar's scans elsewhere). A missing or broken file, a failing iw/ip addr or no
Wi-Fi all count as OUT of scope; no default route at all is fine."""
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
    default_devs: tuple = ()  # interfaces that IPv4 default routes leave through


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
    except UnicodeDecodeError:
        return _broken(path, "not UTF-8")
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
    """The SSID exactly as iw prints it after "SSID: " (spaces kept: they are part of it)."""
    for line in (text or "").splitlines():
        s = line.lstrip()
        if s.startswith("SSID: "):
            return s[len("SSID: "):].rstrip("\r\n") or None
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


def parse_route_json(text: str) -> tuple:
    """Interfaces of `ip -j -4 route show default`, multipath next hops included."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return ()
    devs = []
    for r in data if isinstance(data, list) else []:
        if not isinstance(r, dict):
            continue
        hops = [r] + [h for h in (r.get("nexthops") or []) if isinstance(h, dict)]
        devs += [h["dev"] for h in hops if isinstance(h.get("dev"), str)]
    return tuple(devs)


def _out(run, argv):
    try:
        p = run(argv, capture_output=True, text=True, timeout=TOOL_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def current_link(iface: str, run=subprocess.run) -> Link:
    ssid = parse_iw(_out(run, ["iw", "dev", iface, "link"]) or "")
    ips = parse_ip_json(_out(run, ["ip", "-j", "-4", "addr", "show", "dev", iface]) or "[]")
    devs = parse_route_json(_out(run, ["ip", "-j", "-4", "route", "show", "default"]) or "[]")
    return Link(ssid, ips, devs)


def _addr(ip):
    try:
        return ipaddress.ip_address(ip)
    except ValueError:
        return None


def check(sf: ScopeFile, link: Link, iface: str = "wlan0") -> Scope:
    def out(reason, file_state="ok"):
        return Scope(False, link.ssid, link.ips, None, reason, file_state)

    if sf.state == "missing":
        return out(f"scope file missing: {short_path(sf.path)}", "missing")
    if sf.state == "broken":
        return out(f"scope file broken: {sf.reason}", "broken")
    if not link.ssid:
        return out("no Wi-Fi")
    elsewhere = [d for d in link.default_devs if d != iface]
    if elsewhere:
        return out(f"default route via {elsewhere[0]}")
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
            iface = self._cfg.scope_iface
            return check(load_scope(self._cfg.scope_file), current_link(iface, self._run), iface)
        except Exception as e:  # noqa: BLE001 - fail closed, never raise into the poller
            return Scope(False, None, (), None, f"scope check failed: {type(e).__name__}")
