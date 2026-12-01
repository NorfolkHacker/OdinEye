import pathlib

import pytest
import requests
from fakes import FakeHttp, FakeResp

from runar_ui.config import load
from runar_ui.dev import samples
from runar_ui.ragnar import RagnarClient, parse_status
from runar_ui.snapshot import FetchError

B = "http://127.0.0.1:8000"


def client(http):
    return RagnarClient(load({}), http=http)


def test_parse_status_full():
    s = parse_status(samples.RAGNAR_STATUS)
    assert s.status == "NetworkScanner"
    assert s.says.startswith("Scanning")
    assert s.automation_enabled is True
    assert (s.target_count, s.port_count, s.vulnerability_count) == (12, 48, 3)
    assert (s.credential_count, s.data_count, s.level) == (0, 0, 7)
    assert s.current_ssid == "HomeLab" and s.wifi_connected is True
    assert s.screen_png is None


def test_parse_status_tolerates_missing_and_junk():
    s = parse_status({"target_count": "x", "ragnar_status": None})
    assert s.status == "" and s.target_count == 0 and s.automation_enabled is False


def test_fetch_ok_without_screen():
    http = FakeHttp().on("GET", B + "/api/status", FakeResp(200, samples.RAGNAR_STATUS))
    s = client(http).fetch()
    assert s.level == 7
    assert [c[1] for c in http.calls] == [B + "/api/status"]
    assert http.calls[0][2]["timeout"] == 2.0


def test_fetch_with_screen():
    http = (FakeHttp().on("GET", B + "/api/status", FakeResp(200, samples.RAGNAR_STATUS))
            .on("GET", B + "/screen.png", FakeResp(200, content=b"PNGDATA")))
    c = client(http)
    c.want_screen = True
    assert c.fetch().screen_png == b"PNGDATA"


def test_fetch_screen_failure_is_not_fatal():
    http = FakeHttp().on("GET", B + "/api/status", FakeResp(200, samples.RAGNAR_STATUS))
    c = client(http)
    c.want_screen = True
    assert c.fetch().screen_png is None


@pytest.mark.parametrize("resp,msg", [
    (requests.ConnectionError("refused"), "Ragnar unreachable (:8000)"),
    (requests.Timeout("slow"), "Ragnar unreachable (:8000)"),
    (FakeResp(401, {"error": "auth"}), "Ragnar needs login"),
    (FakeResp(500, {}), "Ragnar HTTP 500"),
    (FakeResp(200, None), "Ragnar sent bad JSON"),
    (FakeResp(200, [1, 2]), "Ragnar sent bad JSON"),
])
def test_fetch_errors(resp, msg):
    http = FakeHttp().on("GET", B + "/api/status", resp)
    with pytest.raises(FetchError, match=msg.replace("(", r"\(").replace(")", r"\)")):
        client(http).fetch()


def test_pause_resume_scan_hit_right_routes():
    ok = FakeResp(200, {"success": True, "message": "Automation disabled - orchestrator sleeping"})
    http = (FakeHttp().on("POST", B + "/api/automation/orchestrator/stop", ok)
            .on("POST", B + "/api/automation/orchestrator/start", FakeResp(200, {"success": True, "message": "awake"}))
            .on("POST", B + "/api/manual/scan/network", FakeResp(200, {"success": True})))
    c = client(http)
    r = c.pause()
    assert r.ok and r.message == "Ragnar pause: Automation disabled - orchestrator sleeping"
    assert c.resume().message == "Ragnar resume: awake"
    assert c.scan().message == "Ragnar scan: done"
    assert all(call[2]["json"] == {} for call in http.calls)


def test_post_failures():
    http = (FakeHttp().on("POST", B + "/api/automation/orchestrator/stop", FakeResp(503, {"success": False, "error": "not initialized"}))
            .on("POST", B + "/api/manual/scan/network", FakeResp(401, None)))
    c = client(http)
    r = c.pause()
    assert not r.ok and r.message == "Ragnar pause: not initialized"
    assert c.scan() .message == "Ragnar needs login"
    r = c.resume()  # no route -> ConnectionError
    assert not r.ok and r.message == "Ragnar resume: unreachable"


def test_actions_use_long_read_timeout_polling_stays_short():
    ok = FakeResp(200, {"success": True})
    http = FakeHttp().on("POST", B + "/api/automation/orchestrator/stop", ok).on("GET", B + "/api/status", FakeResp(200, {}))
    c = client(http)
    c.pause()
    c.fetch()
    assert http.calls[0][2]["timeout"] == (2.0, 12.0)  # Ragnar joins its thread for up to 10 s
    assert http.calls[1][2]["timeout"] == 2.0


def test_post_read_timeout_is_not_unreachable():
    http = (FakeHttp().on("POST", B + "/api/automation/orchestrator/stop", requests.ReadTimeout("slow"))
            .on("POST", B + "/api/automation/orchestrator/start", requests.ConnectTimeout("no route")))
    c = client(http)
    r = c.pause()
    assert not r.ok and r.message == "Ragnar pause: no reply yet (requested; check status light)"
    r = c.resume()  # never connected: really unreachable
    assert not r.ok and r.message == "Ragnar resume: unreachable"


def test_no_wipe_anywhere():
    """Ragnar's /api/kill erases all data. The UI must never be able to call it."""
    assert not [n for n in dir(RagnarClient) if "kill" in n.lower() or "wipe" in n.lower()]
    root = pathlib.Path(__file__).resolve().parents[1] / "runar_ui"
    for f in root.rglob("*.py"):
        text = f.read_text()
        assert "/api/kill" not in text, f
        assert "ERASE_ALL_DATA" not in text, f
