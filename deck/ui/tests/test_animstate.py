import os

import pytest

from runar_ui.animstate import Anim, anim_for
from runar_ui.freshness import Freshness

L = Freshness.LIVE
STATUS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "..", "resources", "images", "status")


@pytest.mark.parametrize("status,expected", [
    ("IDLE", Anim.IDLE), ("", Anim.IDLE), ("LogStandalone", Anim.IDLE), ("LogStandalone2", Anim.IDLE),
    ("NetworkScanner", Anim.SCAN), ("NmapVulnScanner", Anim.SCAN), ("LynisPentestSSH", Anim.SCAN),
    ("BLE", Anim.SCAN), ("BLEPentest", Anim.SCAN), ("AirSnitch", Anim.SCAN),
    ("SSHBruteforce", Anim.ATTACK), ("FTPBruteforce", Anim.ATTACK), ("SQLBruteforce", Anim.ATTACK),
    ("StealFilesSMB", Anim.LOOT), ("StealDataSQL", Anim.LOOT),
    ("SomethingNewUpstream", Anim.SCAN),
])
def test_mapping(status, expected):
    assert anim_for(status, True, L) is expected


def test_paused_beats_action():
    assert anim_for("SSHBruteforce", False, L) is Anim.PAUSED
    assert anim_for("SSHBruteforce", False, Freshness.STALE) is Anim.PAUSED


def test_offline_beats_everything():
    assert anim_for("SSHBruteforce", False, Freshness.OFFLINE) is Anim.OFFLINE
    assert anim_for("IDLE", True, Freshness.OFFLINE) is Anim.OFFLINE


def test_none_status_is_idle():
    assert anim_for(None, True, L) is Anim.IDLE


def test_every_real_ragnar_action_maps():
    names = sorted(os.listdir(STATUS_DIR))
    assert "SSHBruteforce" in names  # guard: path is right
    for n in names:
        assert isinstance(anim_for(n, True, L), Anim)
