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
