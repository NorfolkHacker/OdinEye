import json
import subprocess

import pytest

from runar_ui.config import load
from runar_ui.scope import (Link, ScopeClient, check, current_link, load_scope, parse_ip_json, parse_iw,
                            parse_route_json, short_path)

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


def test_parse_iw_keeps_the_ssid_verbatim():
    assert parse_iw("Connected to x\n\tSSID: HomeLab \n\tfreq: 2437\n") == "HomeLab "
    assert parse_iw("\tSSID:  Lab\r\n") == " Lab"
    assert parse_iw("\tSSID: \n") is None


def test_parse_ip_json():
    assert parse_ip_json(IP_JSON) == ("192.168.1.50",)
    assert parse_ip_json(IP_TWO) == ("10.9.9.9", "192.168.1.7")
    assert parse_ip_json("not json") == ()
    assert parse_ip_json("[]") == ()


ROUTE_WLAN = json.dumps([{"dst": "default", "gateway": "192.168.1.1", "dev": "wlan0", "protocol": "dhcp"}])
ROUTE_ETH = json.dumps([{"dst": "default", "gateway": "192.168.8.1", "dev": "eth0", "metric": 100},
                        {"dst": "default", "gateway": "192.168.1.1", "dev": "wlan0", "metric": 600}])
ROUTE_MULTIPATH = json.dumps([{"dst": "default", "nexthops": [{"gateway": "192.168.1.1", "dev": "wlan0"},
                                                               {"gateway": "10.0.0.1", "dev": "usb0"}]}])


def test_parse_route_json():
    assert parse_route_json(ROUTE_WLAN) == ("wlan0",)
    assert parse_route_json(ROUTE_ETH) == ("eth0", "wlan0")
    assert parse_route_json(ROUTE_MULTIPATH) == ("wlan0", "usb0")
    assert parse_route_json("[]") == ()
    assert parse_route_json("not json") == ()
    assert parse_route_json('{"dev": "eth0"}') == ()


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


def test_check_default_route_elsewhere_is_out_of_scope(tmp_path):
    s = check(good(tmp_path), Link("HomeLab", ("192.168.1.50",), ("eth0", "wlan0")))
    assert not s.in_scope and s.reason == "default route via eth0"
    s = check(good(tmp_path), Link("HomeLab", ("192.168.1.50",), ("wlan0",)), iface="wlan1")
    assert not s.in_scope and s.reason == "default route via wlan0"


def test_check_default_route_via_wifi_or_none_is_fine(tmp_path):
    assert check(good(tmp_path), Link("HomeLab", ("192.168.1.50",), ("wlan0",))).in_scope
    assert check(good(tmp_path), Link("HomeLab", ("192.168.1.50",), ())).in_scope
    assert check(good(tmp_path), Link("HomeLab", ("192.168.1.50",), ("wlan1",)), iface="wlan1").in_scope


def test_check_default_route_rule_comes_after_file_and_wifi_checks(tmp_path):
    assert check(good(tmp_path), Link(None, (), ("eth0",))).reason == "no Wi-Fi"
    m = check(load_scope(str(tmp_path / "nope.json")), Link("HomeLab", ("192.168.1.50",), ("eth0",)))
    assert m.file_state == "missing"
    assert check(good(tmp_path), Link("Evil", ("192.168.1.50",), ("eth0",))).reason == "default route via eth0"


def test_load_not_utf8_is_broken(tmp_path):
    p = tmp_path / "scope.json"
    p.write_bytes(b'{"networks": [{"ssid": "Caf\xe9", "cidrs": ["10.0.0.0/8"]}]}')
    sf = load_scope(str(p))
    assert sf.state == "broken" and sf.reason == "not UTF-8"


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
        # "ip route" / "ip addr" may be given separately; else the tool name answers every call.
        sub = f"{argv[0]} {argv[3]}" if len(argv) > 3 else None
        out = self.outputs[sub] if sub in self.outputs else self.outputs[argv[0]]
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
    assert run.calls[2][0] == ["ip", "-j", "-4", "route", "show", "default"]
    assert run.calls[2][1]["timeout"] == 2.0


def test_current_link_reads_default_routes():
    run = Run({"iw": (0, IW_CONNECTED), "ip addr": (0, IP_JSON), "ip route": (0, ROUTE_ETH)})
    assert current_link("wlan0", run) == Link("HomeLab", ("192.168.1.50",), ("eth0", "wlan0"))
    run = Run({"iw": (0, IW_CONNECTED), "ip addr": (0, IP_JSON), "ip route": (1, "")})
    assert current_link("wlan0", run).default_devs == ()


def test_current_link_tool_failures():
    run = Run({"iw": FileNotFoundError("iw"), "ip": subprocess.TimeoutExpired("ip", 2)})
    assert current_link("wlan0", run) == Link(None, ())
    assert current_link("wlan0", Run({"iw": (1, ""), "ip": (1, "")})) == Link(None, ())


def test_scope_client_passes_the_scope_iface(tmp_path):
    cfg = load({"RUNAR_SCOPE_FILE": write(tmp_path, GOOD)})
    run = Run({"iw": (0, IW_CONNECTED), "ip addr": (0, IP_JSON), "ip route": (0, ROUTE_ETH)})
    s = ScopeClient(cfg, run=run).fetch()
    assert not s.in_scope and s.reason == "default route via eth0"
    run = Run({"iw": (0, IW_CONNECTED), "ip addr": (0, IP_JSON), "ip route": (0, ROUTE_WLAN)})
    assert ScopeClient(cfg, run=run).fetch().in_scope


def test_scope_client_never_raises(tmp_path):
    cfg = load({"RUNAR_SCOPE_FILE": write(tmp_path, GOOD)})
    assert ScopeClient(cfg, run=Run({"iw": (0, IW_CONNECTED), "ip": (0, IP_JSON)})).fetch().in_scope

    def boom(*a, **k):
        raise RuntimeError("x")
    s = ScopeClient(cfg, run=boom).fetch()
    assert not s.in_scope and s.reason == "scope check failed: RuntimeError"
