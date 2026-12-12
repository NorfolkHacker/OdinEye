import os
import re
import shutil
import subprocess

UI = os.path.join(os.path.dirname(__file__), "..")
HOST = os.path.join(UI, "..", "host")


def read(p):
    with open(p) as f:
        return f.read()


def test_polkit_rule_is_narrow():
    rule = read(os.path.join(HOST, "50-runar-deck.rules"))
    assert 'action.id == "org.freedesktop.systemd1.manage-units"' in rule
    assert 'subject.user == "deck"' in rule
    assert 'action.lookup("unit") == "pwnagotchi.service"' in rule
    assert set(re.findall(r'verb == "(\w+)"', rule)) == {"start", "stop", "restart"}
    assert rule.count("polkit.Result.YES") == 1


def test_polkit_rule_is_valid_js_if_node_available():
    if not shutil.which("node"):
        return
    p = subprocess.run(["node", "--check", os.path.join(HOST, "50-runar-deck.rules")], capture_output=True, text=True)
    # node --check needs a .js extension on some versions; fall back to piping
    if p.returncode != 0:
        p = subprocess.run(["node", "--check", "-"], input=read(os.path.join(HOST, "50-runar-deck.rules")),
                           capture_output=True, text=True)
    assert p.returncode == 0, p.stderr


def test_desktop_template():
    d = read(os.path.join(UI, "runar-deck.desktop.in"))
    assert "Exec=@VENV@/bin/runar-deck" in d and "Icon=@ICON@" in d and "Name=OdinEye" in d


def test_install_script_syntax_and_modes():
    script = os.path.join(UI, "install-ui.sh")
    assert os.access(script, os.X_OK)
    assert subprocess.run(["bash", "-n", script]).returncode == 0
    s = read(script)
    for needle in ("--uninstall", "--art", "steamos-add-to-steam", "/etc/polkit-1/rules.d/50-runar-deck.rules",
                   "pip\" install -e", "runar_ui.steamart"):
        assert needle in s, needle
    bad = subprocess.run(["bash", script, "--bogus"], capture_output=True, text=True)
    assert bad.returncode == 2 and "usage" in bad.stdout


def test_install_script_guards_and_marker():
    s = read(os.path.join(UI, "install-ui.sh"))
    for needle in ("pyvenv.cfg", "added-to-steam", "--remove"):
        assert needle in s, needle


# ---- check-host.sh: the login check for a SteamOS update resetting /etc ----

SCRIPTS = os.path.join(UI, "..", "scripts")
CHECK = os.path.join(SCRIPTS, "check-host.sh")
INSTALLED = {  # repo file -> where bringup.sh installs it under /etc
    os.path.join(UI, "..", "quadlets", "ragnar.container"): "containers/systemd/ragnar.container",
    os.path.join(UI, "..", "quadlets", "pwnagotchi.container"): "containers/systemd/pwnagotchi.container",
    os.path.join(HOST, "99-runar-pwnagotchi.rules"): "udev/rules.d/99-runar-pwnagotchi.rules",
}


def fake_etc(tmp_path, complete=True):
    etc = tmp_path / "etc"
    (etc / "containers").mkdir(parents=True)
    if complete:
        (etc / "containers" / "storage.conf").write_text(
            '[storage]\ngraphroot = "/home/runar-containers/storage"\n')
        for src, dst in INSTALLED.items():
            p = etc / dst
            p.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, p)
    return etc


def run_check(etc, state):
    env = dict(os.environ, ODINEYE_ETC=str(etc), ODINEYE_STATE=str(state), DISPLAY="", WAYLAND_DISPLAY="")
    return subprocess.run(["bash", CHECK], capture_output=True, text=True, env=env)


def test_check_host_all_present_clears_flag(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "host-reset").write_text("old\n")
    p = run_check(fake_etc(tmp_path), state)
    assert p.returncode == 0, p.stdout + p.stderr
    assert not (state / "host-reset").exists()


def test_check_host_flags_a_wiped_etc(tmp_path):
    state = tmp_path / "state"
    p = run_check(fake_etc(tmp_path, complete=False), state)
    assert p.returncode == 1
    lines = (state / "host-reset").read_text().splitlines()
    assert lines == ["podman storage setting missing (images can't be found)", "ragnar service missing",
                     "pwnagotchi service missing", "adapter udev rule missing"]
    assert "bringup.sh" in p.stdout


def test_check_host_flags_out_of_date(tmp_path):
    etc = fake_etc(tmp_path)
    (etc / "containers/systemd/ragnar.container").write_text("old\n")
    state = tmp_path / "state"
    assert run_check(etc, state).returncode == 1
    assert (state / "host-reset").read_text() == "ragnar service out of date\n"


def test_check_host_silent_in_console_mode(tmp_path):
    state = tmp_path / "state"
    state.mkdir()
    (state / "console").touch()
    (state / "host-reset").write_text("old\n")
    p = run_check(fake_etc(tmp_path, complete=False), state)
    assert p.returncode == 0 and p.stdout == ""
    assert not (state / "host-reset").exists()


def test_check_unit_and_bringup_wiring():
    unit = read(os.path.join(HOST, "odineye-check.service"))
    assert "ExecStart=/bin/bash %h/runar-deck/src/deck/scripts/check-host.sh" in unit
    assert "SuccessExitStatus=1" in unit and "WantedBy=default.target graphical-session.target" in unit
    bringup = read(os.path.join(SCRIPTS, "bringup.sh"))
    assert "deck/host/odineye-check.service" in bringup and "check-host.sh --quiet" in bringup
    for s in ("check-host.sh", "bringup.sh", "odineye.sh"):
        assert subprocess.run(["bash", "-n", os.path.join(SCRIPTS, s)]).returncode == 0, s
