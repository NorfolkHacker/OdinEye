import os
import subprocess

import pytest
import requests
from fakes import FakeHttp, FakeResp

from runar_ui.config import load
from runar_ui.dev import samples
from runar_ui.pwn import PwnClient, list_handshakes, read_allowlist, usb_wifi_present
from runar_ui.snapshot import FetchError

P = "http://127.0.0.1:8080"
BC = "http://127.0.0.1:8081"


def make_sys_net(tmp_path, usb: bool):
    net = tmp_path / "net"
    dev_pci = tmp_path / "devices" / "pci0000:00" / "0000:01:00.0"
    dev_usb = tmp_path / "devices" / "pci0000:00" / "usb1" / "1-1" / "1-1:1.0"
    for d in (dev_pci, dev_usb):
        d.mkdir(parents=True)
    (net / "wlan0" / "wireless").mkdir(parents=True)
    os.symlink(dev_pci, net / "wlan0" / "device")
    (net / "eth0").mkdir()
    os.symlink(dev_usb, net / "eth0" / "device")  # USB but not wireless: must not count
    if usb:
        (net / "wlan1" / "phy80211").mkdir(parents=True)
        os.symlink(dev_usb, net / "wlan1" / "device")
    return str(net)


def make_pwn_dir(tmp_path, allow_main=None, allow_confd=None, handshakes=samples.HANDSHAKES):
    d = tmp_path / "pwn"
    (d / "handshakes").mkdir(parents=True)
    (d / "conf.d").mkdir()
    main = "[main]\nallowlist = %s\n" % (allow_main or [])
    (d / "config.toml").write_text(main.replace("'", '"'))
    if allow_confd is not None:
        (d / "conf.d" / "scope.toml").write_text(("[main]\nallowlist = %s\n" % allow_confd).replace("'", '"'))
    for i, name in enumerate(handshakes):
        p = d / "handshakes" / name
        p.write_bytes(b"x")
        os.utime(p, (1000 + i * 10, 1000 + i * 10))  # last one is newest
    (d / "handshakes" / "notes.txt").write_text("ignore me")
    return str(d)


def test_usb_wifi_present(tmp_path):
    assert usb_wifi_present(make_sys_net(tmp_path / "a", usb=True)) is True
    assert usb_wifi_present(make_sys_net(tmp_path / "b", usb=False)) is False
    assert usb_wifi_present(str(tmp_path / "missing")) is False


def test_list_handshakes_newest_first(tmp_path):
    d = make_pwn_dir(tmp_path)
    names, age = list_handshakes(os.path.join(d, "handshakes"), now=1100.0)
    assert names[0] == "Lab_aabbcc000005.pcap"
    assert set(names) == set(samples.HANDSHAKES)
    assert age == pytest.approx(70.0)


def test_list_handshakes_empty_and_missing(tmp_path):
    d = make_pwn_dir(tmp_path, handshakes=())
    assert list_handshakes(os.path.join(d, "handshakes"), 0.0) == ((), None)
    assert list_handshakes(str(tmp_path / "nope"), 0.0) is None


def test_read_allowlist_confd_overrides(tmp_path):
    assert read_allowlist(make_pwn_dir(tmp_path / "a")) == ()
    assert read_allowlist(make_pwn_dir(tmp_path / "b", allow_main=["A"])) == ("A",)
    assert read_allowlist(make_pwn_dir(tmp_path / "c", allow_main=["A"], allow_confd=["MyLabAP", "aa:bb:cc:dd:ee:ff"])) == ("MyLabAP", "aa:bb:cc:dd:ee:ff")
    assert read_allowlist(str(tmp_path / "missing")) == ()


def test_read_allowlist_bad_toml_ignored(tmp_path):
    d = make_pwn_dir(tmp_path, allow_main=["A"])
    with open(os.path.join(d, "conf.d", "broken.toml"), "w") as f:
        f.write("[[[ nope")
    assert read_allowlist(d) == ("A",)


def client(tmp_path, http, run=None, usb=True, **dirkw):
    cfg = load({"RUNAR_PWN_DIR": make_pwn_dir(tmp_path, **dirkw)})
    return PwnClient(cfg, http=http, run=run or (lambda *a, **k: None), wall=lambda: 1100.0,
                     sys_net=make_sys_net(tmp_path, usb=usb))


def test_fetch_ok(tmp_path):
    http = (FakeHttp().on("GET", P + "/ui", FakeResp(200, content=b"FACE"))
            .on("GET", BC + "/api/session", FakeResp(200, samples.BETTERCAP_SESSION)))
    s = client(tmp_path, http, allow_confd=["MyLabAP"]).fetch()
    assert s.face_png == b"FACE"
    assert s.ap_count == 3 and s.recon_running is True
    assert s.handshake_count == 4 and s.latest_handshake == "Lab_aabbcc000005.pcap"
    assert s.allowlist == ("MyLabAP",)
    assert http.calls[1][2]["auth"] == ("pwnagotchi", "pwnagotchi")


def test_fetch_face_only(tmp_path):
    http = FakeHttp().on("GET", P + "/ui", FakeResp(200, content=b"FACE"))
    s = client(tmp_path, http).fetch()
    assert s.face_png == b"FACE" and s.ap_count is None and s.recon_running is None


def test_fetch_recon_stopped(tmp_path):
    sess = {"modules": [{"name": "wifi", "running": False}], "wifi": {"aps": []}}
    http = FakeHttp().on("GET", BC + "/api/session", FakeResp(200, sess))
    s = client(tmp_path, http).fetch()
    assert s.recon_running is False and s.ap_count == 0 and s.face_png is None


def test_fetch_down_no_adapter(tmp_path):
    with pytest.raises(FetchError, match="No USB Wi-Fi adapter: plug in the AC1L"):
        client(tmp_path, FakeHttp(), usb=False).fetch()


def test_fetch_down_with_adapter(tmp_path):
    with pytest.raises(FetchError, match="Pwnagotchi not running"):
        client(tmp_path, FakeHttp(), usb=True).fetch()


def test_recon_commands(tmp_path):
    http = FakeHttp().on("POST", BC + "/api/session", FakeResp(200, {"success": True, "msg": ""}))
    c = client(tmp_path, http)
    assert c.recon_off() .message == "Pwn recon off: done"
    assert c.recon_on().ok
    assert [k["json"] for _, _, k in http.calls] == [{"cmd": "wifi.recon off"}, {"cmd": "wifi.recon on"}]


def test_recon_uses_action_timeout(tmp_path):
    http = FakeHttp().on("POST", BC + "/api/session", FakeResp(200, {"success": True}))
    client(tmp_path, http).recon_off()
    assert http.calls[0][2]["timeout"] == (2.0, 12.0)


def test_recon_read_timeout(tmp_path):
    http = FakeHttp().on("POST", BC + "/api/session", requests.ReadTimeout("slow"))
    r = client(tmp_path, http).recon_off()
    assert not r.ok and r.message == "Pwn recon off: no reply yet (requested; check status light)"


def test_recon_errors(tmp_path):
    c = client(tmp_path, FakeHttp())
    assert c.recon_off().message == "Pwn recon off: bettercap unreachable"
    http = FakeHttp().on("POST", BC + "/api/session", FakeResp(400, {"success": False, "msg": "wifi.recon already stopped"}))
    r = client(tmp_path / "x", http).recon_off()
    assert not r.ok and r.message == "Pwn recon off: wifi.recon already stopped"


class Run:
    def __init__(self, rc=0, stderr=""):
        self.rc, self.stderr, self.calls = rc, stderr, []

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        return subprocess.CompletedProcess(argv, self.rc, "", self.stderr)


def test_systemctl_ok(tmp_path):
    run = Run()
    c = client(tmp_path, FakeHttp(), run=run)
    assert c.stop_service().message == "pwnagotchi.service: stop done"
    assert c.start_service().ok and c.restart_service().ok
    assert run.calls[0] == ["systemctl", "--no-ask-password", "stop", "pwnagotchi.service"]


def test_start_and_restart_do_not_block_but_stop_does(tmp_path):
    run = Run()
    c = client(tmp_path, FakeHttp(), run=run)
    c.stop_service()
    c.start_service()
    c.restart_service()
    assert "--no-block" not in run.calls[0]  # e-stop step 3 waits for the stop
    assert run.calls[1] == ["systemctl", "--no-ask-password", "--no-block", "start", "pwnagotchi.service"]
    assert run.calls[2] == ["systemctl", "--no-ask-password", "--no-block", "restart", "pwnagotchi.service"]


def test_systemctl_denied(tmp_path):
    run = Run(1, "Failed to stop pwnagotchi.service: Interactive authentication required.\n")
    r = client(tmp_path, FakeHttp(), run=run).stop_service()
    assert not r.ok and r.message == "systemctl stop: not permitted: install polkit rule"


def test_systemctl_other_error(tmp_path):
    run = Run(5, "Failed to stop pwnagotchi.service: Unit pwnagotchi.service not loaded.\n")
    r = client(tmp_path, FakeHttp(), run=run).stop_service()
    assert not r.ok and r.message == "systemctl stop: Failed to stop pwnagotchi.service: Unit pwnagotchi.service not loaded."


def test_systemctl_missing_binary(tmp_path):
    def boom(*a, **k):
        raise FileNotFoundError("systemctl")
    r = client(tmp_path, FakeHttp(), run=boom).stop_service()
    assert not r.ok and r.message.startswith("systemctl stop:")
