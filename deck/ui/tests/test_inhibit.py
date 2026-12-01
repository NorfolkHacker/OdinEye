import subprocess

from runar_ui.inhibit import INHIBIT_ARGV, Inhibitor, _die_with_parent


class Proc:
    def __init__(self):
        self.terminated = False
        self.dead = False

    def poll(self):
        return 0 if self.dead else None

    def terminate(self):
        self.terminated = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


class Popen:
    def __init__(self):
        self.procs = []
        self.kwargs = []

    def __call__(self, argv, **kw):
        assert argv == INHIBIT_ARGV
        self.kwargs.append(kw)
        p = Proc()
        self.procs.append(p)
        return p


def test_argv():
    assert INHIBIT_ARGV[:2] == ["systemd-inhibit", "--what=sleep:idle"]
    assert "--who=Runar-Deck" in INHIBIT_ARGV
    assert INHIBIT_ARGV[-2:] == ["sleep", "infinity"]


def test_set_on_off_idempotent():
    po = Popen()
    i = Inhibitor(popen=po)
    i.set(True)
    i.set(True)
    assert len(po.procs) == 1 and i.active
    i.set(False)
    assert po.procs[0].terminated and not i.active
    i.set(False)
    assert len(po.procs) == 1


def test_restarts_if_child_died():
    po = Popen()
    i = Inhibitor(popen=po)
    i.set(True)
    po.procs[0].dead = True
    i.set(True)
    assert len(po.procs) == 2


def test_missing_binary():
    def nope(argv, **kw):
        raise FileNotFoundError("systemd-inhibit")
    i = Inhibitor(popen=nope)
    i.set(True)
    assert not i.active and i.available is False
    i.close()


def test_close_releases():
    po = Popen()
    i = Inhibitor(popen=po)
    i.set(True)
    i.close()
    assert po.procs[0].terminated and not i.active


def test_popen_gets_pdeathsig_hook():
    po = Popen()
    i = Inhibitor(popen=po)
    i.set(True)
    kw = po.kwargs[0]
    assert kw["preexec_fn"] is _die_with_parent
    assert kw["stdout"] is subprocess.DEVNULL
    assert kw["stderr"] is subprocess.DEVNULL


def test_gives_up_after_three_self_exits():
    po = Popen()
    i = Inhibitor(popen=po)
    i.set(True)
    for _ in range(3):
        po.procs[-1].dead = True
        i.set(True)
    assert len(po.procs) == 3
    assert i.available is False
    assert not i.active
    i.set(True)
    assert len(po.procs) == 3
    assert not i.active


class FakeLibc:
    def __init__(self):
        self.calls = []

    def prctl(self, *args):
        self.calls.append(args)
        return 0


def test_die_with_parent_uses_libc_loaded_at_import(monkeypatch):
    import ctypes
    import signal

    from runar_ui import inhibit

    def no_load_after_fork(*a, **k):
        raise AssertionError("libc must not be loaded in the forked child")

    libc = FakeLibc()
    monkeypatch.setattr(inhibit, "_LIBC", libc)
    monkeypatch.setattr(ctypes, "CDLL", no_load_after_fork)
    _die_with_parent()
    assert libc.calls == [(inhibit.PR_SET_PDEATHSIG, signal.SIGTERM)]


def test_die_with_parent_without_libc_is_a_noop(monkeypatch):
    from runar_ui import inhibit

    monkeypatch.setattr(inhibit, "_LIBC", None)
    _die_with_parent()  # must not raise
