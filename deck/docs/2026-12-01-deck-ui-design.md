# Runar-Deck UI: design (Phase 3)

**Date:** 2026-12-01 · **Status:** implemented (laptop-tested; Deck check pending)
**Scope:** the Game Mode front-end in `deck/ui/`. It runs on the Steam Deck host and shows Ragnar and Pwnagotchi side by side, driven by the controller.

## 1. Goal

Launch "Runar-Deck" from Steam's Game Mode and get one full-screen (1280×800) app that:

- shows **Ragnar** as a full-colour cybernetic character (the user's Norfolk Hacker avatar) in place of the 1-bit viking, animated by what Ragnar is doing, with Ragnar's stats beside it;
- shows **Pwnagotchi's** face (recoloured) with AP and handshake counts;
- lets the controller pause/resume each one, trigger a scan, switch views, and **emergency-stop** everything;
- keeps the Deck awake while either one is active.

Out of scope here: Ragnar's `scope.json` scope lock, low-battery throttling and loot export (Phase 4). Building and starting the containers is Phases 1–2.

## 2. Decisions

| Decision | Choice | Why |
|---|---|---|
| Front-end | Native **pygame** (SDL2) app, plus a Start-menu entry that opens the full Ragnar dashboard in a browser | SDL2 maps the Deck's controls natively. Ragnar's web dashboard is made for a mouse |
| Pwnagotchi | Runs **at the same time** as Ragnar in its own container (Phase 2), shown in the same app | Upstream Ragnar *swaps* between the two because they share one e-paper screen on a Pi. The Deck has a real screen and two radios |
| Emergency stop | **Stops, never deletes.** Ragnar orchestrator stop → bettercap `wifi.recon off` → `systemctl stop pwnagotchi.service` | Ragnar's `/api/kill` erases `ragnar.db`, `data/` and the repo, with no login needed. **The UI never calls `/api/kill`** and the client has no method for it |
| Look | Green/purple neon (palette in §5) | The user's usual look |
| Character | The Norfolk Hacker avatar as pixel art: hooded, silver robot face plate, single purple cyclops eye | User's choice. Replaces Ragnar's viking in this UI only. Ragnar's own frames are untouched |
| Ragnar `screen.png` | Not the main panel. Available as the **raw** view, recoloured | It is a monochrome e-paper image and clashes with the colour UI |
| Scope banner | Pwn side shows real state (`PASSIVE`, or `SCOPED: n targets` from `main.allowlist`). Ragnar side shows amber `UNSCOPED` until Phase 4 | The Ragnar scope lock does not exist yet. Don't pretend otherwise |

## 3. Backends the UI talks to

All are on `127.0.0.1` (host network). The UI runs as user `deck`.

| Source | Endpoint | Used for |
|---|---|---|
| Ragnar | `GET :8000/api/status` | `ragnar_status` (current action), `ragnar_says`, `orchestrator_status`, `automation_enabled`, `target_count`, `port_count`, `vulnerability_count`, `credential_count`, `data_count`, `level`, `wifi_connected`, `current_ssid` |
| Ragnar | `GET :8000/screen.png` | Raw view only |
| Ragnar | `POST :8000/api/automation/orchestrator/stop` / `…/start` | Pause / resume (A button, emergency stop) |
| Ragnar | `POST :8000/api/manual/scan/network` with body `{}` | Manual scan (Y). Ragnar detects the local CIDR itself |
| Pwnagotchi | `GET :8080/ui` | Face PNG (1-bit, recoloured) |
| bettercap | `GET :8081/api/session` (basic auth `pwnagotchi`/`pwnagotchi`, set in `deck-pwnagotchi.cap`, which binds 127.0.0.1) | AP count (`wifi.aps`), and whether `wifi.recon` is running (`modules[name="wifi"].running`) |
| bettercap | `POST :8081/api/session` `{"cmd": "wifi.recon off"}` / `on` | Pause / resume Pwn (B button, emergency stop) |
| Host files | `/home/deck/runar-deck/pwnagotchi/handshakes/*.pcap*` | Handshake count, latest name and age, loot list. If the directory can't be read, show "?" rather than an error |
| Host files | `/home/deck/runar-deck/pwnagotchi/config.toml` + `conf.d/*.toml` | `main.allowlist` (scope banner) |
| systemd | `systemctl stop/start/restart pwnagotchi.service` | Emergency stop, Start → restart pwnagotchi. Allowed for `deck` by the polkit rule (§7) |
| systemd | `systemd-inhibit --what=sleep:idle` | Stay awake (§6) |

Ragnar's login: the dashboard is bound to `lo` and `deck/config/enforced.json` sets no local login, so `/api/*` is reachable without a session. If a login is set later, Ragnar answers 401. The UI shows "Ragnar needs login: see deck/docs" in the panel rather than failing silently. Supporting a login is not in scope.

## 4. Components (`deck/ui/runar_ui/`)

Each unit has one job and can be tested on its own.

| Module | Job | Interface |
|---|---|---|
| `config.py` | Endpoints, paths, timings, palette. Env overrides (`RUNAR_RAGNAR_URL`, `RUNAR_PWN_URL`, `RUNAR_BETTERCAP_URL`, `RUNAR_PWN_DIR`) so the dev fakes can be swapped in | `Config` dataclass, `load()` |
| `snapshot.py` | Immutable data types | `RagnarState`, `PwnState`, `Snapshot[T](ok, data, error, fetched_at)` |
| `ragnar.py` | Ragnar HTTP client + parser | `fetch() -> Snapshot[RagnarState]`, `pause()`, `resume()`, `scan()`, each returning `ActionResult(ok, message)`. **No kill/wipe method** |
| `pwn.py` | Pwnagotchi face + bettercap client + handshake/config file readers | `fetch() -> Snapshot[PwnState]`, `recon_off()`, `recon_on()`, `restart_service()` |
| `poller.py` | One daemon thread per source, fetching every 1 s (HTTP timeout 2 s). Publishes the latest snapshot under a lock and never raises | `Poller(fetch_fn, interval)`, `.latest()`, `.stop()` |
| `freshness.py` | Classifies a snapshot as live (<5 s), stale (5–15 s) or offline (>15 s, or never fetched) | `freshness(snapshot, now) -> Live/Stale/Offline` |
| `animstate.py` | Maps a Ragnar action name to an animation state (§5) | `anim_for(ragnar_status, automation_enabled, freshness) -> Anim` |
| `actions.py` | Turns intents into backend calls. Owns emergency-stop sequencing and the STOPPED latch | `Actions.handle(intent) -> list[ActionResult]`, `.stopped` |
| `inhibit.py` | Starts/stops a `systemd-inhibit … sleep infinity` child process | `Inhibitor.set(active: bool)` |
| `input.py` | SDL controller + keyboard events → intents. Select-hold timer (3.0 s) with progress 0–1 | `InputMapper.feed(event, now)`, `.hold_progress(now)`, yields `Intent` |
| `sprites.py` | Loads sprite sheets, recolours 1-bit PNGs (black → bg, white → neon), nearest-neighbour scaling, glow | pure functions over `pygame.Surface` |
| `views.py` | Pure drawing: `draw_split`, `draw_ragnar`, `draw_pwn`, `draw_loot`, `draw_raw`, `draw_bar`, `draw_toasts`, `draw_stopped_banner`, `draw_menu` | `(surface, model, now) -> None` |
| `app.py` | Main loop at 30 fps: read pollers → build view model → handle intents → draw. Owns the view index, menu and toasts | `main()` |
| `art/make_sprites.py` | Generates the avatar sprite sheets and the Steam grid/hero art from code (no hand-drawn files) | script → `art/out/*.png` |
| `dev/fake_backends.py` | Fake :8000/:8080/:8081 from JSON/PNG fixtures, with switches to simulate down, slow or 401 | `python -m runar_ui.dev.fake_backends` |

## 5. Look, character and layout

**Palette:** background `#0c0a1d` · panel `#141130` · line `#2e2862` · primary neon green `#39ff14` · secondary neon purple `#b026ff` · text `#ebe8ff` · muted `#a9a3d6` · warning amber `#ffb547` · stop red `#ff5d73`. The glow is a blurred, 40%-alpha copy of the shape behind it in the same colour. Monospace font throughout: DejaVu Sans Mono, which pygame finds on SteamOS, falling back to pygame's default.

**Character:** a 64×64 pixel-art sprite drawn ×5 = 320×320. Hooded figure, silver face plate, one purple cyclops eye, green circuit trim on the hood. Six animation states, each 4–8 frames:

| Anim | Ragnar actions | Motion |
|---|---|---|
| `idle` | `IDLE`, `LogStandalone*`, empty | slow eye pulse |
| `scan` | `NetworkScanner`, `NmapVulnScanner`, `LynisPentestSSH`, `BLE*`, `AirSnitch`, **any unknown action** | the eye sweeps a scan-line |
| `attack` | `*Bruteforce` | eye flicker, horizontal glitch slices |
| `loot` | `StealFiles*`, `StealData*` | green data-stream particles toward the bottom |
| `paused` | `automation_enabled == false` (beats the action) | visor dimmed, eye dark purple |
| `offline` | freshness Offline (beats everything) | static noise, eye off |

**Split view (default):**

```
┌──────────────────────────────── RUNAR-DECK ───────────────────── 14:32 ─┐
│ ┌─ RAGNAR ── wlan0 · <ssid> ───────┐ ┌─ PWNAGOTCHI ── mon0 ────────────┐ │
│ │   [cyborg 320×320]  "<ragnar_says>"│ │   [face PNG, recoloured green]  │ │
│ │ <ragnar_status>                  │ │ APs n · HS n · PASSIVE|SCOPED n │ │
│ │ targets ports vulns creds loot LVL│ │ last: <file> <age>              │ │
│ └──────────────────────────────────┘ └─────────────────────────────────┘ │
│ [A] Ragnar ⏸ [B] Pwn ⏸ [X] view [Y] scan  ⚠ UNSCOPED  🔋 78%  ●R ●P      │
└──────────────────────────────────────────────────────────────────────────┘
```

**Other views:** Ragnar full-screen (bigger cyborg, all stats) · Pwn full-screen · Loot (credential/data counts, the latest 20 handshake files) · Raw (Ragnar `screen.png` recoloured and scaled).

**Bottom bar:** controller hints that change with state (⏸/▶), the scope banner, battery % from `/sys/class/power_supply/BAT1/capacity` (first `BAT*` found; hidden if there is none), and the two status lights (green live, amber stale, red offline).

## 6. Controls and behaviour

| Input | Intent | Effect |
|---|---|---|
| A | `TOGGLE_RAGNAR` | orchestrator stop if automation is on, otherwise start |
| B | `TOGGLE_PWN` | bettercap `wifi.recon off` if it's running, otherwise `on` |
| X | `NEXT_VIEW` | split → Ragnar → Pwn → loot → raw → split |
| L1 / R1 | `PREV_VIEW` / `NEXT_VIEW` | |
| Y | `SCAN` | Ragnar manual network scan |
| Start | `MENU` | menu: Resume all (only while STOPPED) · Open Ragnar dashboard (`xdg-open http://127.0.0.1:8000`) · Restart pwnagotchi · Quit |
| Select held 3.0 s | `EMERGENCY_STOP` | see below. A red ring fills while held; letting go early cancels it |
| Keyboard (dev) | arrows, Enter = A, Backspace = B, X/Y/Q/E, Esc = menu, held S = Select | |

**Emergency stop:** it runs (1) Ragnar orchestrator stop, (2) bettercap `wifi.recon off`, (3) `systemctl stop pwnagotchi.service`, **each one even if an earlier step failed**. Then it latches `stopped = True`. While stopped, the red STOPPED banner covers the top of the screen and lists each step as ✓ or ✗ with the reason. A, B and Y are ignored, with the toast "Stopped: Start → Resume all". **Resume all** runs `systemctl start pwnagotchi.service` and then Ragnar orchestrator start, and clears the latch. Recon comes back with the pwnagotchi start.

**Toasts:** every action result shows for 3 s in the top right: ✓ green, ✗ amber with the message.

**Stay awake:** the inhibitor is active while (Ragnar `automation_enabled` and live) or (bettercap recon running and live). Otherwise it is released, and always on quit (`atexit` + SIGTERM handler).

## 7. Host files and install

- `deck/host/50-runar-deck.rules` (polkit): lets user `deck` run `start`, `stop` and `restart` on **`pwnagotchi.service` only**, via `org.freedesktop.systemd1.manage-units` checked against `action.lookup("unit")` and `action.lookup("verb")`.
- `deck/ui/install-ui.sh` (run as `deck`, idempotent; it needs sudo only for the polkit rule):
  - creates the venv `~/runar-deck/ui-venv` (pygame, requests);
  - installs `~/.local/share/applications/runar-deck.desktop` (`Exec=~/runar-deck/ui-venv/bin/python -m runar_ui.app`);
  - runs `steamos-add-to-steam` on it, and copies grid/hero art from `art/out/` into Steam's `userdata/*/config/grid/` when the shortcut's app ID can be found (otherwise it prints how to set it by hand);
  - `--uninstall` reverses all of it.
- The fork is expected at `/home/deck/runar-deck/src` (same as the quadlets). The UI runs from there.
- Phase 4's `deck/install.sh` will call `install-ui.sh` later.

## 8. Failure handling

- A poller never raises. Any exception (timeout, refused connection, bad JSON, bad PNG, HTTP ≥ 400) becomes `Snapshot(ok=False, error=<short text>)` and keeps the previous good `data` for display.
- Live / stale / offline thresholds: 5 s and 15 s. Offline shows the `offline` animation plus "Ragnar unreachable (:8000)" or "Pwnagotchi not running".
- Pwnagotchi with no adapter (the service is inactive, nothing on :8080/:8081) shows "No USB Wi-Fi adapter: plug in the AC1L" instead of an error.
- HTTP 401 from Ragnar shows "Ragnar needs login".
- Polkit denies `systemctl`: that emergency-stop step is marked ✗ "not permitted: install polkit rule". Recon off (step 2) still stops radio activity.
- No game controller: keyboard still works and the bar shows "no controller". Plugging one in is picked up through `CONTROLLERDEVICEADDED`.

## 9. Testing

Everything below runs on the Parrot laptop. No Deck or podman needed.

- **Unit (pytest):** `animstate` (every action in `resources/images/status/`, unknown → scan, paused/offline precedence) · `freshness` boundaries · `ragnar`/`pwn` parsers against fixtures captured from real code shapes, plus errors (timeout, 401, bad JSON) · `actions` emergency stop with each step failing in turn (every step still attempted, latch set, A/B/Y blocked, resume clears it) · `input` hold timer (3.0 s fires once, early release cancels, progress values) · `inhibit` toggling with a fake process runner · allowlist reading from `config.toml` + `conf.d`.
- **Render:** with `SDL_VIDEODRIVER=dummy`, each view is drawn from fixture models to `deck/ui/tests/out/*.png` (git-ignored) for visual review, and the tests check size and that nothing crashes.
- **Integration:** `fake_backends.py` + the real app in a 1280×800 window on the laptop: toggle backends down and up, press every key, check toasts, the latch and the status lights.
- **On the Deck (manual):** the PLAN.md Phase 3 check: launch from Game Mode, both animate, every button works, and the Deck stays awake (`systemd-inhibit --list` shows Runar-Deck).

## 10. File layout

```
deck/ui/
  pyproject.toml            # package runar_ui, deps pygame, requests; pytest config
  install-ui.sh
  runar-deck.desktop.in
  runar_ui/
    __init__.py config.py snapshot.py ragnar.py pwn.py poller.py freshness.py
    animstate.py actions.py inhibit.py input.py sprites.py views.py app.py
    art/make_sprites.py  art/out/          # generated; committed so the Deck needs no build step
    dev/fake_backends.py dev/fixtures/
  tests/
deck/host/50-runar-deck.rules
```
