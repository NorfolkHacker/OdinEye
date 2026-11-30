"""Build-time patches for pwnagotchiworking, applied by the Containerfile.

Each patch asserts its target text exists exactly once, so an upstream change
fails the image build instead of shipping a silently unpatched pwnagotchi.

1-2. From Ragnar's scripts/install_pwnagotchi.sh (verified there on hardware):
     authenticate the bettercap event WebSocket explicitly, and count *.pcap as
     well as *.pcapng handshakes.
3.   Runar-Deck scope lock: `main.allowlist`. Upstream only has `whitelist`
     (networks to skip), so everything else in range is a target. With an
     allowlist set, only listed SSIDs / BSSIDs / OUIs are interacted with.
     Deauth and associate are forced off when the allowlist is empty, so the
     unit is passive unless someone has written down what is in scope.
"""
import sys
from pathlib import Path

root = Path(sys.argv[1]) / "pwnagotchi"


def patch(rel, old, new):
    p = root / rel
    s = p.read_text()
    n = s.count(old)
    if n != 1:
        sys.exit(f"patch_pwnagotchi: expected 1 match in {rel}, found {n}:\n{old}")
    p.write_text(s.replace(old, new))
    print(f"patched {rel}")


# 1. bettercap event WebSocket auth (websockets>=14 drops URL userinfo)
patch("bettercap.py", "import websockets\n", "import websockets\nimport base64\n")
patch(
    "bettercap.py",
    "max_queue=max_queue) as ws:",
    "max_queue=max_queue, extra_headers={'Authorization': 'Basic ' + "
    "base64.b64encode((self.username + ':' + self.password).encode()).decode()}) as ws:",
)

# 2. handshake count
patch("utils.py", 'os.path.join(path, "*.pcapng")', 'os.path.join(path, "*.pcap*")')

# 3. allowlist + passive unless scoped
patch(
    "agent.py",
    "        Automata.__init__(self, config, view)\n",
    "        _deck_apply_scope(config)\n"
    "        Automata.__init__(self, config, view)\n",
)
patch(
    "agent.py",
    "class Agent(Client, Automata, AsyncAdvertiser):\n",
    '''def _deck_allowlist(config):
    return [str(x) for x in config['main'].get('allowlist', []) or []]


def _deck_apply_scope(config):
    """Runar-Deck: no deauth/associate without an allowlist."""
    allow = _deck_allowlist(config)
    p = config['personality']
    if allow:
        logging.info("[deck] scope: allowlist of %d entries; deauth=%s associate=%s",
                     len(allow), p.get('deauth'), p.get('associate'))
    elif p.get('deauth') or p.get('associate'):
        logging.warning("[deck] scope: main.allowlist is empty, forcing deauth and associate OFF (passive only)")
        p['deauth'] = False
        p['associate'] = False
    else:
        logging.info("[deck] scope: passive only (deauth and associate off)")


def _deck_in_scope(allow, ap):
    if not allow:
        return True
    mac = ap['mac'].lower()
    lowered = {a.lower() for a in allow}
    return ap['hostname'] in allow or mac in lowered or mac[:8] in lowered


class Agent(Client, Automata, AsyncAdvertiser):
''',
)
patch(
    "agent.py",
    "        whitelist = self._config['main']['whitelist']\n        aps = []\n",
    "        whitelist = self._config['main']['whitelist']\n"
    "        allowlist = _deck_allowlist(self._config)\n"
    "        aps = []\n",
)
patch(
    "agent.py",
    "                elif ap['hostname'] in whitelist or ap['mac'][:13].lower() in whitelist or ap['mac'].lower() in whitelist:\n"
    "                    continue\n",
    "                elif ap['hostname'] in whitelist or ap['mac'][:13].lower() in whitelist or ap['mac'].lower() in whitelist:\n"
    "                    continue\n"
    "                elif not _deck_in_scope(allowlist, ap):\n"
    "                    continue\n",
)
