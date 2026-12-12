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


def test_enforced_ethernet_scans_off():
    with open(os.path.join(DECK, "config", "enforced.json")) as f:
        assert json.load(f)["ethernet_scan_enabled"] is False


def test_scope_example_explains_non_ascii_ssids():
    with open(os.path.join(DECK, "config", "scope.example.json")) as f:
        assert "\\xNN" in json.load(f)["_comment"]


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


def test_host_reset_flag_default_and_override():
    assert Config().host_reset_flag == "/home/deck/.local/state/runar-deck/host-reset"
    assert load({"RUNAR_HOST_RESET_FLAG": "/tmp/hr"}).host_reset_flag == "/tmp/hr"
