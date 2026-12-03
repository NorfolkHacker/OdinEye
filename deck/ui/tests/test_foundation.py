import pytest

from runar_ui.battery import read_battery
from runar_ui.config import PALETTE, Config, load
from runar_ui.freshness import Freshness, freshness
from runar_ui.snapshot import EMPTY, ActionResult, Snapshot


def test_config_defaults_are_loopback():
    c = load({})
    assert c.ragnar_url == "http://127.0.0.1:8000"
    assert c.pwn_url == "http://127.0.0.1:8090"
    assert c.bettercap_url == "http://127.0.0.1:8091"
    assert c.pwn_dir == "/home/deck/runar-deck/pwnagotchi"
    assert (c.width, c.height, c.fps) == (1280, 800, 30)
    assert c.hold_seconds == 3.0
    assert c.http_timeout == 2.0 and c.action_timeout == (2.0, 12.0)


def test_config_env_overrides():
    c = load({
        "RUNAR_RAGNAR_URL": "http://127.0.0.1:18000",
        "RUNAR_PWN_URL": "http://127.0.0.1:18080",
        "RUNAR_BETTERCAP_URL": "http://127.0.0.1:18081",
        "RUNAR_PWN_DIR": "/tmp/pwn",
    })
    assert c.ragnar_url.endswith(":18000")
    assert c.pwn_url.endswith(":18080")
    assert c.bettercap_url.endswith(":18081")
    assert c.pwn_dir == "/tmp/pwn"


@pytest.mark.parametrize("url", ["http://localhost:18000", "http://[::1]:18000", "http://127.0.0.1"])
def test_config_accepts_loopback_overrides(url):
    assert load({"RUNAR_RAGNAR_URL": url}).ragnar_url == url


@pytest.mark.parametrize("var", ["RUNAR_RAGNAR_URL", "RUNAR_PWN_URL", "RUNAR_BETTERCAP_URL"])
@pytest.mark.parametrize("url", ["http://192.168.1.5:8000", "http://example.com", "http://127.0.0.1.evil.com:80",
                                 "http://0.0.0.0:8000", "not a url"])
def test_config_rejects_non_loopback_overrides(var, url):
    with pytest.raises(ValueError, match=var):
        load({var: url})


def test_palette_exact():
    assert PALETTE["bg"] == (0x0C, 0x0A, 0x1D)
    assert PALETTE["green"] == (0x39, 0xFF, 0x14)
    assert PALETTE["purple"] == (0xB0, 0x26, 0xFF)
    assert PALETTE["red"] == (0xFF, 0x5D, 0x73)
    assert PALETTE["amber"] == (0xFF, 0xB5, 0x47)
    assert set(PALETTE) == {"bg", "panel", "line", "green", "purple", "text", "muted", "amber", "red"}


def test_freshness_boundaries():
    assert freshness(EMPTY, 100.0) is Freshness.OFFLINE
    s = Snapshot(ok=True, data=1, error=None, fetched_at=100.0)
    assert freshness(s, 100.0) is Freshness.LIVE
    assert freshness(s, 104.99) is Freshness.LIVE
    assert freshness(s, 105.0) is Freshness.STALE
    assert freshness(s, 114.99) is Freshness.STALE
    assert freshness(s, 115.0) is Freshness.OFFLINE


def test_action_result_fields():
    r = ActionResult(True, "done")
    assert r.ok and r.message == "done"


def test_battery_reads_first_bat(tmp_path):
    (tmp_path / "AC").mkdir()
    (tmp_path / "BAT1").mkdir()
    (tmp_path / "BAT1" / "capacity").write_text("78\n")
    assert read_battery(str(tmp_path)) == 78


def test_battery_missing_or_bad(tmp_path):
    assert read_battery(str(tmp_path / "nope")) is None
    (tmp_path / "BAT0").mkdir()
    (tmp_path / "BAT0" / "capacity").write_text("garbage")
    assert read_battery(str(tmp_path)) is None


def test_config_is_frozen():
    c = Config()
    try:
        c.fps = 60
    except Exception:
        return
    raise AssertionError("Config must be frozen")
