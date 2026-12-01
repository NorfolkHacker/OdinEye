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
    assert "Exec=@VENV@/bin/runar-deck" in d and "Icon=@ICON@" in d and "Name=Runar-Deck" in d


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
