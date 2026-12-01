import pytest

from runar_ui.config import load
from runar_ui.dev.fake_backends import FakeState, make_pwn_dir, start_servers
from runar_ui.pwn import PwnClient
from runar_ui.ragnar import RagnarClient
from runar_ui.snapshot import FetchError


@pytest.fixture
def servers(tmp_path):
    state = FakeState()
    srv = start_servers(state, ports=(0, 0, 0))
    ports = [s.server_address[1] for s in srv]
    cfg = load({"RUNAR_RAGNAR_URL": f"http://127.0.0.1:{ports[0]}",
                "RUNAR_PWN_URL": f"http://127.0.0.1:{ports[1]}",
                "RUNAR_BETTERCAP_URL": f"http://127.0.0.1:{ports[2]}",
                "RUNAR_PWN_DIR": make_pwn_dir(str(tmp_path), scoped=True)})
    yield state, cfg
    for s in srv:
        s.shutdown()
        s.server_close()


def test_real_clients_against_fakes(servers):
    state, cfg = servers
    rc, pc = RagnarClient(cfg), PwnClient(cfg)
    r = rc.fetch()
    assert r.level == 7 and r.automation_enabled
    assert rc.pause().ok
    assert rc.fetch().automation_enabled is False
    rc.want_screen = True
    assert rc.fetch().screen_png.startswith(b"\x89PNG")
    p = pc.fetch()
    assert p.face_png.startswith(b"\x89PNG") and p.ap_count == 3 and p.recon_running
    assert p.allowlist == ("MyLabAP",) and p.handshake_count == 4
    assert pc.recon_off().ok
    assert pc.fetch().recon_running is False


def test_ragnar_401(tmp_path):
    srv = start_servers(FakeState(), ports=(0, 0, 0), pwn=False, ragnar_401=True)
    try:
        cfg = load({"RUNAR_RAGNAR_URL": f"http://127.0.0.1:{srv[0].server_address[1]}"})
        with pytest.raises(FetchError, match="Ragnar needs login"):
            RagnarClient(cfg).fetch()
    finally:
        for s in srv:
            s.shutdown()
            s.server_close()
