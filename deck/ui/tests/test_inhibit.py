from runar_ui.inhibit import INHIBIT_ARGV, Inhibitor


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

    def __call__(self, argv, **kw):
        assert argv == INHIBIT_ARGV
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
