# OdinEye: build plan (v2)

**Goal:** Run Ragnar (the project Morrolan/Runar was forked from) on a **Steam Deck OLED running SteamOS**, with a **Pwnagotchi** running alongside it on an external USB Wi-Fi adapter. Both creatures appear on the Deck's screen and can be driven with the controller.

**Date:** 2026-11-29 (v2: rebased on upstream Ragnar after answers to the v1 questions)
**Base:** PierreGode/Ragnar @ `3e1688f` (2026-11-29)

> **Scope and legality.** Ragnar brute-forces services and copies files off them. Pwnagotchi deauths Wi-Fi clients and captures handshakes. Use either one only on networks and hosts you own or have written permission to test. Phase 4 adds a scope lock.

---

## 0. Decisions made

| Question | Answer / decision | Why |
|---|---|---|
| OS | **SteamOS** | User's answer |
| Model | **OLED** (Qualcomm QCA2066, `ath11k`) | User's answer. The internal Wi-Fi can't do monitor mode, so it stays in managed mode for Ragnar and Steam |
| Monitor radio | **The user's external USB adapter** | Chipset still to confirm (§1) |
| Which upstream | **PierreGode/Ragnar, not Morrolan/Runar** | Runar has **0 commits of its own** and is **3,360 commits behind** Ragnar (last push 2025-11-25). Ragnar is active (pushed today, about 1k stars) and has since gained most of what this port needs |
| Pwngrid / mesh | **Off (offline)** | Pwngrid reports your unit's identity and stats to a public server and adds a Go service plus keys, for little practical value. Pwnagotchi works fully without it. It can be turned on later with one config line |

### What upstream Ragnar already provides (v1 planned to build these)

| Need | Already in Ragnar |
|---|---|
| Run with no e-paper or GPIO | `RAGNAR_HEADLESS=1`. A no-op EPD still renders `web/screen.png` (`display.py:179-214`) |
| Container | `Dockerfile` (Debian bookworm, python 3.11), `docker-compose.yml` (host network, NET_ADMIN/NET_RAW), `docker-compose.hardware.yml` (privileged, USB, rfkill, dbus) |
| x86 / pacman | The installer detects amd64 and `pacman` (`install_ragnar.sh:384-424`) |
| Two Wi-Fi interfaces | `multi_interface.py`, `wifi_interfaces.py` (auto-detects interfaces, no hard-coded `wlan0`) |
| Pwnagotchi | **Pwnagotchi Bridge**: `scripts/install_pwnagotchi.sh` installs PierreGode/pwnagotchiworking (a jayofelony derivative), headless web UI on :8080, monitor mode as `mon0` on the external adapter, `monstart`/`monstop`, plus a dashboard tab at Config → Pwnagotchi Bridge. Docs: `docs/PWNAGOTCHI.md` |
| Battery | `sysfs_battery.py` reads `/sys/class/power_supply`, which works on the Deck |
| Bigger-machine features | `server_capabilities.py` unlocks advanced scanning and kiosk mode above 2 GB RAM. The Deck has 16 GB |

So the job is now **SteamOS packaging, running both at once, a Deck front-end, and safety**, rather than a port.

---

## 1. Your adapter: check it first

Plug it into the Deck (Desktop Mode → Konsole):

```bash
lsusb                                   # chipset / USB ID
iw dev                                  # interface name (likely wlan1)
iw phy | grep -A12 "Supported interface modes" | grep -i monitor
sudo iw dev wlan1 interface add mon0 type monitor && sudo ip link set mon0 up
sudo aireplay-ng --test mon0            # injection test (run in the container if aircrack-ng isn't on host)
```

| Chipset | Verdict on SteamOS |
|---|---|
| MT7612U (AWUS036ACM), AR9271 (AWUS036NHA), RT5370 | ✅ Driver is in the kernel. Monitor mode and injection both work |
| **MT7921AU** (AWUS036AXM/AXML) | ⚠️ Monitor mode works, but **Ragnar's own testing found bettercap couldn't inject deauths** with it, so it captures very little (`docs/PWNAGOTCHI.md`). Fine for passive recon. Test before relying on it. *(This corrects v1, which recommended it.)* |
| RTL8812BU / RTL8822BU (USB ID `0bda:b812` / `0bda:b82c`, common in no-name "AC1200" sticks) | ⚠️ In-kernel `rtw88_8822bu` driver (Linux ≥ 6.2, so SteamOS has it). Monitor mode works, but injection with rtw88 USB is unreliable. Test before relying on it |
| RTL8812AU (AWUS036ACH, USB ID `0bda:8812`) / other Realtek 88xxAU | ❌ Needs an out-of-tree DKMS driver, and SteamOS can't keep one across updates. Workable only with a lot of effort. Swap for an MT7612U if this is what you have |

---

## 2. Architecture on SteamOS

SteamOS replaces `/usr` on every update, so nothing goes into the system itself. Everything lives in **rootful podman** containers (podman ships with SteamOS). Their systemd quadlets go in `/etc/containers/systemd/` and data goes in `/home/deck/runar-deck/`. `/home` survives updates. `/etc` was meant to, but SteamOS 3.9.8 reset `/etc/containers` and `/etc/udev/rules.d`, so a login check (`odineye-check.service`, a user unit in `/home`) flags a reset and `bringup.sh` repairs it.

```
┌───────────── Steam Deck OLED · SteamOS ─────────────────────────────┐
│ Game Mode → "OdinEye" (non-Steam shortcut)                       │
│     └─ deck-ui (pygame/SDL2, 1280x800, gamepad)                     │
│          ├─ Ragnar pane   ← :8000 screen.png + JSON API             │
│          └─ Pwn pane      ← :8080 face/status API                   │
│                                                                     │
│ podman (rootful, --net=host)                                        │
│   ragnar.container       upstream Dockerfile, RAGNAR_HEADLESS=1     │
│                          cap NET_ADMIN/NET_RAW, iface wlan0         │
│   pwnagotchi.container   Debian bookworm + install_pwnagotchi.sh    │
│                          privileged, bettercap + pwnagotchi, mon0   │
│                                                                     │
│ wlan0  (internal ath11k, managed)  → LAN  → Ragnar                  │
│ wlan1→mon0 (USB adapter, monitor)  → air  → Pwnagotchi              │
│ /home/deck/runar-deck/{ragnar,pwnagotchi}/  data, config, handshakes│
└─────────────────────────────────────────────────────────────────────┘
```

**Both at once, not a swap.** Ragnar's bridge is built to *swap*: the native `ragnar.service` stops pwnagotchi and bettercap in its `ExecStartPre` (`install_ragnar.sh:1938`) because on a Pi they share one e-paper screen. The Deck has a real screen and two radios, so we run them **concurrently** in separate containers. Neither container has the other's systemd units, so the swap logic can't fire. We keep Ragnar's bridge tab for status only.

**Why the containers run Debian rather than Arch:** upstream's Dockerfile and the pwnagotchi installer are both apt-based and tested that way. The host being Arch-based doesn't matter to a container.

---

## 3. Phased plan

### Phase 0: Setup (an hour or two)
- [ ] Run the §1 adapter checks and write the chipset and interface name into `notes/hardware.md`.
- [ ] Set a sudo password (`passwd`) and check `podman --version`.
- [ ] Fork **PierreGode/Ragnar** → `NorfolkHacker/OdinEye` and keep `upstream` tracking for regular merges. Deck-specific files go in a `deck/` folder so merges stay clean.
- [ ] Pin interface names with a systemd `.link` file in `/etc/systemd/network/` (internal MAC → `wlan0`, USB MAC → `wlan1`).
- [ ] Tell NetworkManager not to manage the USB adapter: a drop-in at `/etc/NetworkManager/conf.d/99-unmanaged-wlan1.conf` with `unmanaged-devices=mac:<usb-mac>`.

### Phase 1: Ragnar in podman (half a day to a day)
- [ ] `podman build -t ragnar:deck -f Dockerfile .` from the fork, using the upstream Dockerfile unchanged.
- [x] Quadlet `deck/quadlets/ragnar.container` *(written 2026-11-30)*: `Network=host`, `AddCapability=NET_ADMIN NET_RAW`, `Environment=RAGNAR_HEADLESS=1`, volumes → `/home/deck/runar-deck/ragnar/{data,config,certs}`, plus the fork's `deck/` read-only (the fork is expected at `/home/deck/runar-deck/src`). No extra mount for the battery: `/sys` is already visible read-only in a rootful container, so check `sysfs_battery` sees it. `/run/dbus` (Bluetooth) left out for now.
- [x] Set Ragnar's preferred interface to `wlan0` in config: `deck/config/enforced.json` (`wifi_default_interface`, `wifi_allowed_scan_interfaces: ["wlan0"]`, max 1 scan interface), written over `shared_config.json` on every start by `deck/bin/ragnar-entry.sh`. No exclude list needed. Still to confirm on the Deck that it never touches the USB adapter.
- [x] Turn off the AP/captive-portal fallback (`wifi_auto_ap_fallback: false`). **Upstream bug found and fixed locally:** the endless loop ignored that switch, and on "no internet" it disconnected Wi-Fi and ran `ip addr flush` on the interface, which in a host-network container would cut the Deck off its LAN. Fix in `wifi_manager.py` + `tests/test_ap_fallback_config.py` (4 tests; full suite 2123 pass, 1 failure in `test_env_manager` that fails on upstream too). Good first upstream PR.
- [x] Dashboard bound to 127.0.0.1 only (`web_bind_interface: "lo"`), so it isn't exposed to whatever Wi-Fi the Deck joins.
- [ ] **Check:** reboot, open `http://localhost:8000`, scan your own LAN, watch `screen.png` update, and confirm the battery % shows.

### Phase 2: Pwnagotchi in podman (1–2 days)
Written 2026-11-30 in `deck/pwnagotchi/`, `deck/quadlets/pwnagotchi.container` and `deck/host/`. **Not yet built** (no podman on the Parrot box).
- [x] `deck/pwnagotchi/Containerfile`. **Doesn't run Ragnar's `install_pwnagotchi.sh`**: that script is tied to systemd and the Ragnar swap, and would abort at `systemctl start ragnar`. Instead the Containerfile repeats its steps directly:
  - builds bettercap from jayofelony's `pcapng` branch (Go 1.25, pinned `16a9918`), installs pwnagotchiworking (pinned `d32dbbc`) with Ragnar's hand-made dependency list, and adds the `pillow_compat` module that upstream `cli.py` imports but doesn't ship.
  - `patch_pwnagotchi.py` applies Ragnar's two runtime fixes (event-WebSocket auth, `*.pcap*` count). It **fails the build** if upstream code moves, rather than skipping a fix.
  - Local check: patches apply, and `import pwnagotchi.cli` works with exactly that dependency list. On this machine `dbus-python`/`python-prctl` need `libdbus-1-dev`/`libcap-dev`, which the image installs.
- [x] **Scope lock, moved up from Phase 4.** The v2 plan said to put your own SSIDs in `main.whitelist`, which is backwards: the whitelist lists networks to *skip*, and everything else in range is a target. Fixes:
  - A new **`main.allowlist`**, patched into `agent.py`: only listed SSIDs, BSSIDs or OUIs are targets.
  - **deauth/associate are off by default and forced off whenever the allowlist is empty.** Out of the box the unit is passive.
  - Turn attacks on in `~/runar-deck/pwnagotchi/conf.d/scope.toml` (example in `config.toml`).
  - Tested with pwnagotchi's real `load_config` + `get_access_points()` against a fake session: default passive; attacks with no list forced off; attacks with a list target only the listed APs.
  - Passive capture still records any handshake bettercap overhears. Only active attacks are scoped.
- [x] **bettercap API on 127.0.0.1.** The stock `pwnagotchi-auto` caplet binds 0.0.0.0:8081 with the published password `pwnagotchi`, so with host networking anyone on the Deck's Wi-Fi could drive bettercap. Ragnar's installer leaves it like that. We ship `deck-pwnagotchi.cap` instead. The face UI is also 127.0.0.1-only, rather than Ragnar's `0.0.0.0` with password `ragnar`.
- [x] `config.toml`: `iface = "mon0"`, display off, grid/advertise off, auto-update/auto_backup off, zram `fs.memory` off (no init in a container), 2.4 GHz + non-DFS 5 GHz channels. Copied over `/etc/pwnagotchi/config.toml` on every start; your own settings go in `conf.d/`.
- [x] `entrypoint.sh` picks the first **USB** Wi-Fi adapter (or `PWN_STA_IF`) and **refuses a non-USB radio**, so the Deck's ath11k can never go into monitor mode. Then it runs `monstart` → bettercap → pwnagotchi, and `monstop` on stop. With no adapter it exits cleanly.
- [x] Quadlet `deck/quadlets/pwnagotchi.container`: host network, `--privileged` for now, `~/runar-deck/pwnagotchi` → `/etc/pwnagotchi` (config, keys, handshakes, logs). Not started at boot.
- [x] udev rule `deck/host/99-runar-pwnagotchi.rules`: plugging in the AC1L (`0bda:b812`) starts the service. On unplug, bettercap dies, the container exits, and the restart finds no adapter and stops.
  - If a second USB Wi-Fi stick is plugged in too, set `PWN_STA_IF` in the quadlet, because auto-detect takes the first USB adapter.
- [ ] **Check on the Deck:** `sudo podman build -t localhost/pwnagotchi:deck deck/pwnagotchi`, install the quadlet + udev rule, plug in the AC1L. Then:
  - the face is up on `127.0.0.1:8090`, and `ss -ltnp` shows 8090/8091 on 127.0.0.1 only
  - with `scope.toml` listing **your own** test AP, it captures that AP's handshake
  - `wlan0`, Ragnar and Steam carry on undisturbed
  - unplugging returns the service to inactive

### Phase 3: Deck UI (2–3 days)
- [x] `deck/ui/`: Python + pygame (SDL2 already maps the Deck's controls). It runs on the host from a venv in `/home/deck`, or as a Flatpak'd Python if the system Python is missing modules. *(built 2026-12-01, laptop-tested)*
- [x] Layout at 1280×800: left, Ragnar's `screen.png` scaled up with nearest-neighbour. Right, the pwnagotchi face, AP count, handshakes and channel. Bottom bar: battery, `wlan0`/`mon0` state, **IN SCOPE / OUT OF SCOPE**. *(built 2026-12-01, laptop-tested)*
- [x] Controls: **A** pause/resume Ragnar · **B** pause/resume pwnagotchi (bettercap `wifi.recon off`) · **X** cycle views (split / Ragnar / Pwn / loot) · **Y** manual scan · **L1/R1** tabs · **Start** settings · **Select (hold 3 s)** kill switch → emergency stop (Ragnar orchestrator stop, `wifi.recon off`, stop `pwnagotchi.service`). Never `/api/kill`: it erases all data. *(built 2026-12-01, laptop-tested)*
- [x] Hold `systemd-inhibit --what=sleep:idle` while either one is active. *(built 2026-12-01, laptop-tested)*
- [x] Use `steamos-add-to-steam` with a `.desktop` file, plus grid and hero art. *(built 2026-12-01, laptop-tested)*
- [ ] Fallback if pygame is a pain: Ragnar already has a Chromium kiosk mode (`docs/kiosk.md`). Point a kiosk at a small local page that frames :8000 and :8080 side by side.
- [ ] **Check:** launch from Game Mode, both animate, every button works, and the Deck stays awake during a session.
  - Still to check on the Deck:
    - Steam Input's View button arrives as SDL BACK
    - controller hot-plug works
    - SIGTERM from Steam quits cleanly
    - `systemd-inhibit --list` shows OdinEye and Steam's suspend obeys it
    - B-pause (`wifi.recon off`) holds across pwnagotchi epochs
    - SteamOS Python is 3.11 or newer

### Phase 4: Safety and polish (1–2 days)
- [x] **Scope lock (Ragnar side):** `scope.json` lists allowed CIDRs and SSIDs. (Pwnagotchi side done in Phase 2: `main.allowlist`.) The Deck UI refuses to start or unpause Ragnar outside scope (it checks the current SSID and subnet). Use Ragnar's own target filters/config where they exist, and add an upstream PR if not. *(built 2026-12-01 as Phase 4a, laptop-tested)*
- [x] Brute-force and file-stealing actions **off by default** in the Deck config. Recon and vuln scans stay on. *(built 2026-12-01 as Phase 4a, laptop-tested)*
- [ ] Below 20 % battery, pause pwnagotchi and lower Ragnar's scan concurrency.
- [ ] An "Export loot" button zips data and handshakes to `~/Downloads`.
- [ ] `deck/install.sh` is idempotent: it builds images, installs quadlets, the `.link` and NetworkManager files, the udev rule and the Steam shortcut. `--uninstall` reverses all of it.
- [ ] **Check:** a SteamOS update (switch to the beta channel to force one), then reboot. Everything comes back.
- [x] Re-plugging the USB adapter restarts `pwnagotchi.service` via the udev rule even while the UI is STOPPED: until fixed, unplug the adapter to be sure. *(fixed in 4a)*
- [ ] "Open Ragnar dashboard" opens Ragnar's full web UI, which still has Ragnar's own wipe button (typed `ERASE_ALL_DATA` confirmation); the no-wipe guarantee covers the Game Mode UI only.
- [x] Follow-up: refuse "Resume all" while emergency-stop steps are still running (race found in final review). *(fixed in 4a)*
- **4a on-Deck checks:** create ~/runar-deck/scope.json from deck/config/scope.example.json; leave the network and watch Ragnar pause; reboot and confirm Ragnar is paused and the bar is right; emergency stop, re-plug the AC1L, and check systemctl status pwnagotchi shows the condition failed; Resume all brings it back; confirm iw is installed on SteamOS; dock on Ethernet: bar shows out of scope (default route via eth0); `systemctl cat pwnagotchi.service` shows ExecCondition; consider RequiresMountsFor=/home.
- [ ] Resume all can occasionally be re-paused by the stopped-guard; fix with Actions.hold_pause().
- [ ] A slow in-flight resume can outlive the 3 s quit drain; set a quitting epoch before the quit pause.
- [ ] Scope default-route check ignores policy routing (Tailscale/WireGuard tables).

### Phase 4b: Web scanners, console mode, recovery (built 2026-12-05)
- [x] Nikto (with HTTPS) and sqlmap built into the Ragnar image. Ragnar's container can't see tools installed on SteamOS, so they can't go on the host. *(layer test-built rootless)*
- [x] ZAP: the `org.zaproxy.ZAP` Flatpak as the `odineye-zap` user service on 127.0.0.1:8095. Ragnar uses it via `RAGNAR_ZAP_REMOTE_URL`/`KEY`, loaded by `ragnar-entry.sh`. *(start/answer/stop tested on the Deck)*
- [x] `odineye stop|start|status`: console mode, a flag both quadlets check with `ExecCondition`. *(tested against stubs)*
- [x] `deck/scripts/rebuild.sh`: back up, rebuild with no cache, reinstall and start; `--update`, `--reset-repo`, `--list`, `--restore`. *(backup/restore tested against stubs)*
- **4b on-Deck checks:** `bringup.sh --rebuild` builds Ragnar and Adv Scan shows Nikto, SQLMap and ZAP as ready; run a Nikto scan against an HTTPS target; `odineye stop`, reboot, and confirm `systemctl status ragnar` shows the condition failed and ZAP is off; plug in the AC1L and pwnagotchi stays off; `odineye start` brings everything back; `odineye stop --game` from Desktop Mode lands in Game Mode; a full `rebuild.sh` run, then `rebuild.sh --restore` with the backup it made.

### Phase 5: Upstream (ongoing)
- [ ] Merge PierreGode/Ragnar regularly and rebuild the images.
- [ ] Offer the generic pieces back to Ragnar as PRs: interface exclude list, a Steam Deck entry in hardware detection (`/sys/class/dmi/id/product_name` = `Galileo` for OLED, `Jupiter` for LCD), and a "concurrent mode" for the Pwnagotchi bridge on two-radio, screen-equipped hosts.

**Rough total: 5–8 days**, down from 9–14 in v1 because upstream already covers headless mode, Docker, multi-interface support and the pwnagotchi installer.

---

## 4. Risks

| Risk | Mitigation |
|---|---|
| The adapter is a Realtek DKMS type or MT7921AU with no injection | Run the §1 test first. An MT7612U costs about £35 |
| SteamOS update | Everything in `/etc` + `/home` + containers. Test on the beta channel |
| Ragnar and pwnagotchi both try to grab `wlan1` | Interface exclude list in Ragnar, unmanaged in NetworkManager, and the pwnagotchi container owns `mon0` |
| `install_pwnagotchi.sh` assumes a full systemd Pi | Patch at build time. Fallback: bettercap + `hcxdumptool` with a small face in deck-ui |
| `--privileged` pwnagotchi container | Narrow it to `NET_ADMIN NET_RAW` + `--device` once it works |
| Deck sleeps mid-capture | systemd-inhibit lock |
| Legal | Scope lock (pwnagotchi `allowlist`, attacks forced off without one), offensive actions off by default, kill switch on the controller |

## 5. Adapter status
- Adapter: the AC1L is a **Realtek RTL88x2BU (`0bda:b812`, `rtw88_8822bu`)**. **Tested 2026-11-29 on kernel 7.1 (Parrot): monitor mode OK, injection working on ch 1/6/11, 100% replies from almost every AP.** Use it as the Pwnagotchi radio. Re-run `scripts/adapter-test.sh` on the Deck to confirm on the SteamOS kernel. The user also owns a Netgear A7000 (RTL8814AU, `rtw88_8814au`), the fallback candidate.
