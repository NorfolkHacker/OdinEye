"""Fake Ragnar, pwnagotchi and bettercap for testing the UI on a laptop.

    python -m runar_ui.dev.fake_backends [--ragnar-down] [--pwn-down] [--ragnar-401] [--scoped] [--ssid NAME] [--ip ADDR]

It prints an `env ... runar-deck` line: run that in a second terminal.
Ragnar's action cycles every 5 s so every cyborg animation shows up.
"""
import argparse
import io
import json
import os
import shlex
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pygame

from . import samples

JSON = "application/json"
PNG = "image/png"


class FakeState:
    def __init__(self):
        self.lock = threading.Lock()
        self.automation = True
        self.recon = True
        self.t0 = time.time()

    def ragnar_status(self):
        with self.lock:
            j = dict(samples.RAGNAR_STATUS)
            j["automation_enabled"] = self.automation
            acts = samples.CYCLE_ACTIONS
            j["ragnar_status"] = acts[int((time.time() - self.t0) // 5) % len(acts)]
            j["ragnar_says"] = samples.SAYS.get(j["ragnar_status"], j["ragnar_says"])
            return j

    def session(self):
        with self.lock:
            j = json.loads(json.dumps(samples.BETTERCAP_SESSION))
            for m in j["modules"]:
                if m["name"] == "wifi":
                    m["running"] = self.recon
            return j


def _png(lines, w=250, h=122, big=36):
    pygame.font.init()
    s = pygame.Surface((w, h))
    s.fill((255, 255, 255))
    f_big = pygame.font.Font(pygame.font.match_font("dejavusans"), big)
    f_small = pygame.font.Font(pygame.font.match_font("dejavusansmono"), 12)
    s.blit(f_small.render(lines[0], False, (0, 0, 0)), (4, 4))
    img = f_big.render(lines[1], False, (0, 0, 0))
    s.blit(img, img.get_rect(center=(w // 2, h // 2 + 6)))
    buf = io.BytesIO()
    pygame.image.save(s, buf, "x.png")
    return buf.getvalue()


def _handler(get_routes, post_routes):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            fn = get_routes.get(self.path.split("?")[0])
            self._send(*(fn() if fn else (404, b"{}", JSON)))

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else b""
            fn = post_routes.get(self.path.split("?")[0])
            self._send(*(fn(body) if fn else (404, b"{}", JSON)))

    return H


def _serve(port, handler):
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def start_servers(state, ports=(18000, 18080, 18081), ragnar=True, pwn=True, ragnar_401=False):
    servers = []

    def ok(msg):
        return (200, json.dumps({"success": True, "message": msg}).encode(), JSON)

    def set_auto(v, msg):
        def fn(_body):
            with state.lock:
                state.automation = v
            return ok(msg)
        return fn

    if ragnar:
        status = (lambda: (401, b'{"error":"Authentication required"}', JSON)) if ragnar_401 else \
                 (lambda: (200, json.dumps(state.ragnar_status()).encode(), JSON))
        get_r = {"/api/status": status,
                 "/screen.png": lambda: (200, _png(["RAGNAR  LVL 7", "ᚱ ᚨ ᚷ"], big=40), PNG)}
        post_r = {"/api/automation/orchestrator/stop": set_auto(False, "Automation disabled - orchestrator sleeping"),
                  "/api/automation/orchestrator/start": set_auto(True, "Automation enabled - orchestrator awake"),
                  "/api/manual/scan/network": lambda _b: ok("scan started")}
        servers.append(_serve(ports[0], _handler(get_r, post_r)))

    if pwn:
        def face():
            with state.lock:
                awake = state.recon
            return (200, _png(["CH 6  APS 3  PWND 4", "(◕‿‿◕)" if awake else "(⇀‿‿↼)"]), PNG)

        def cmd(body):
            try:
                c = json.loads(body or b"{}").get("cmd", "")
            except ValueError:
                c = ""
            with state.lock:
                if c == "wifi.recon off":
                    state.recon = False
                elif c == "wifi.recon on":
                    state.recon = True
            return (200, b'{"success": true, "msg": ""}', JSON)

        servers.append(_serve(ports[1], _handler({"/ui": face}, {})))
        servers.append(_serve(ports[2], _handler(
            {"/api/session": lambda: (200, json.dumps(state.session()).encode(), JSON)},
            {"/api/session": cmd})))
    return servers


def make_pwn_dir(base, scoped):
    d = os.path.join(base, "pwnagotchi")
    os.makedirs(os.path.join(d, "handshakes"), exist_ok=True)
    os.makedirs(os.path.join(d, "conf.d"), exist_ok=True)
    with open(os.path.join(d, "config.toml"), "w") as f:
        f.write("[main]\nallowlist = []\n")
    scope = os.path.join(d, "conf.d", "scope.toml")
    if scoped:
        with open(scope, "w") as f:
            f.write('[main]\nallowlist = ["MyLabAP"]\n')
    elif os.path.exists(scope):
        os.remove(scope)
    now = time.time()
    for i, name in enumerate(samples.HANDSHAKES):
        p = os.path.join(d, "handshakes", name)
        with open(p, "wb") as f:
            f.write(b"x")
        os.utime(p, (now - 600 + i * 120, now - 600 + i * 120))
    return d


def make_net_fakes(base, ssid, ip):
    """Fake `iw`/`ip` for the scope check, plus a matching scope.json (HomeLab,
    192.168.1.0/24) and a private stop-flag path. Put `bin` first on PATH."""
    bin_dir = os.path.join(base, "bin")
    os.makedirs(bin_dir, exist_ok=True)
    if ssid:
        iw = ("#!/bin/sh\nprintf 'Connected to aa:bb:cc:00:00:01 (on wlan0)\\n\\tSSID: %s\\n\\tfreq: 2437\\n' "
              + shlex.quote(ssid) + "\n")
    else:
        iw = "#!/bin/sh\necho 'Not connected.'\n"
    addr = [{"ifname": "wlan0", "addr_info": [{"family": "inet", "local": ip, "prefixlen": 24}]}] if ip else []
    route = [{"dst": "default", "gateway": "192.168.1.1", "dev": "wlan0"}] if ip else []
    ip_sh = ("#!/bin/sh\ncase \" $* \" in\n"
             "  *' route '*) cat <<'EOF'\n" + json.dumps(route) + "\nEOF\n  ;;\n"
             "  *) cat <<'EOF'\n" + json.dumps(addr) + "\nEOF\n  ;;\nesac\n")
    for name, body in (("iw", iw), ("ip", ip_sh)):
        p = os.path.join(bin_dir, name)
        with open(p, "w") as f:
            f.write(body)
        os.chmod(p, 0o755)
    scope_file = os.path.join(base, "scope.json")
    with open(scope_file, "w") as f:
        json.dump({"networks": [{"ssid": "HomeLab", "cidrs": ["192.168.1.0/24"]}]}, f)
    return {"bin": bin_dir, "scope_file": scope_file, "estop_flag": os.path.join(base, "state", "estop")}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ragnar-down", action="store_true")
    ap.add_argument("--pwn-down", action="store_true")
    ap.add_argument("--ragnar-401", action="store_true")
    ap.add_argument("--scoped", action="store_true", help="put MyLabAP in conf.d/scope.toml")
    ap.add_argument("--ssid", default="HomeLab", help='fake Wi-Fi name ("" = not connected)')
    ap.add_argument("--ip", default="192.168.1.50", help='fake wlan0 IPv4 ("" = none); 10.0.0.5 = out of scope')
    a = ap.parse_args(argv)
    base = tempfile.mkdtemp(prefix="runar-fake-")
    pwn_dir = make_pwn_dir(base, a.scoped)
    net = make_net_fakes(base, a.ssid, a.ip)
    start_servers(FakeState(), ragnar=not a.ragnar_down, pwn=not a.pwn_down, ragnar_401=a.ragnar_401)
    print("Fake backends up. In another terminal run:\n")
    print(f"  env PATH={net['bin']}:$PATH RUNAR_RAGNAR_URL=http://127.0.0.1:18000 "
          f"RUNAR_PWN_URL=http://127.0.0.1:18080 RUNAR_BETTERCAP_URL=http://127.0.0.1:18081 "
          f"RUNAR_PWN_DIR={pwn_dir} RUNAR_SCOPE_FILE={net['scope_file']} "
          f"RUNAR_ESTOP_FLAG={net['estop_flag']} RUNAR_WINDOWED=1 .venv/bin/runar-deck\n", flush=True)
    print("Keys: Enter=A  Backspace=B  X  Y  Q/E or arrows=L1/R1  Esc=Start  hold S=Select. Ctrl-C to stop.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
