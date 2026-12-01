import datetime
import os

from runar_ui.estop import EstopFlag

T = datetime.datetime(2026, 12, 1, 21, 0, tzinfo=datetime.timezone.utc)


def test_write_since_clear(tmp_path):
    f = EstopFlag(str(tmp_path / "state" / "runar-deck" / "estop"), now=lambda: T)
    assert not f.exists() and f.since() is None
    assert f.write() is None
    assert f.exists() and f.since() == "2026-12-01T21:00:00+00:00"
    assert not os.path.exists(f.path + ".tmp")
    assert f.clear() is None and not f.exists()
    assert f.clear() is None  # already gone is fine


def test_write_failure_is_reported(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    f = EstopFlag(str(blocker / "sub" / "estop"))
    assert f.write() and not f.exists()


def test_clear_failure_is_reported(tmp_path):
    d = tmp_path / "estop"
    d.mkdir()
    (d / "x").write_text("y")  # a non-empty directory cannot be removed with os.remove
    assert EstopFlag(str(d)).clear()
