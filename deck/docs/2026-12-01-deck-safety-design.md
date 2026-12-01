# Runar-Deck safety (Phase 4a): design

**Date:** 2026-12-01 · **Status:** implemented (laptop-tested; Deck check pending)
**Builds on:** the Phase 3 UI (`deck/docs/2026-12-01-deck-ui-design.md`), merged at `835fe4ff`.
**Scope:** the Ragnar scope lock, attacks locked off, an emergency stop that survives a re-plug or reboot, and the "Resume all" race. Low-battery throttling, Export loot and `deck/install.sh` are Phase 4b.

## 1. Decisions

| Question | Answer |
|---|---|
| What is "in scope"? | **SSID and subnet.** wlan0 is connected to a listed SSID, **and** one of its IPv4 addresses is inside a CIDR listed *for that same SSID*, **and** no IPv4 default route leaves through another interface (a docked Ethernet would carry Ragnar's scans elsewhere). |
| Leaving scope while Ragnar runs | **Pause Ragnar at once** (orchestrator stop). Ragnar does not auto-resume when the Deck comes back into scope. |
| Quitting the UI | **Pause Ragnar.** Ragnar never runs unattended from this UI. |
| Ragnar at boot | **Always paused**, with attacks off: `manual_mode: true` and `enable_attacks: false` are enforced on every container start. |
| Pwnagotchi | It keeps its own scope (`main.allowlist`, Phase 2). The Ragnar scope lock does not touch it, and leaving scope pauses **Ragnar only**. |
| No scope file | Fail closed: nothing is in scope, so Ragnar can't be resumed from the UI. |
| Editing scope | By hand in Desktop Mode. The UI shows the current SSID and IP to copy, and has no "trust this network" button. |

## 2. Scope file

The scope file is `~/runar-deck/scope.json` on the host (`/home/deck/runar-deck/scope.json`). The env var `RUNAR_SCOPE_FILE` overrides the path for tests and the laptop.

```json
{
  "networks": [
    {"ssid": "HomeLab", "cidrs": ["192.168.1.0/24"]},
    {"ssid": "Lab-5G",  "cidrs": ["10.20.0.0/16", "10.21.0.0/16"]}
  ]
}
```

How it's read:
- **SSID match:** exact and case-sensitive.
- **CIDRs:** parsed with `ipaddress.ip_network(strict=False)`.
- **Validation:** each network needs a non-empty `ssid` string and at least one valid CIDR. Any invalid entry makes the whole file **broken**, and a broken file means nothing is in scope. The reason names the first problem, such as `networks[1].cidrs[0] "10.20.0.0/33" is not a network`.

An example file, `deck/config/scope.example.json`, is shipped. The installer (4b) copies it into place only if none exists.

## 3. Components

### 3.1 `runar_ui/scope.py` (new)

- `load_scope(path) -> ScopeFile`, where ScopeFile is `ok | missing | broken(reason)` plus its network list. It is pure, apart from reading the file.
- `current_link(iface, run=subprocess.run) -> Link(ssid: str|None, ips: tuple[str], default_devs: tuple[str])`:
  - The SSID comes from `iw dev wlan0 link`: the text after the first `SSID: ` on that line, verbatim (spaces kept). "Not connected." gives `None`.
  - The IPs come from `ip -j -4 addr show dev wlan0`, which is JSON: `addr_info[].local`.
  - The default-route interfaces come from `ip -j -4 route show default`: each route's `dev`, plus `nexthops[].dev` for a multipath route.
  - The interface name comes from the config value `scope_iface`, default `wlan0`.
  - Any tool error, timeout (2 s each) or bad output gives no SSID / no IPs, so out of scope. A failing route call gives `default_devs=()`, which is fine on its own: the wlan0 checks still apply.
- `check(scope_file, link, iface="wlan0") -> Scope(in_scope: bool, ssid, ips, matched: str|None, reason: str)`. `ScopeClient` passes `cfg.scope_iface`. The `reason` is the text shown in the UI. The cases, checked in this order:
  - `scope file missing: ~/runar-deck/scope.json`
  - `scope file broken: <reason>` (also `cannot read: …` and `not UTF-8`)
  - `no Wi-Fi`
  - `default route via eth0`: any IPv4 default route whose interface is not `iface` puts the Deck out of scope, whatever the SSID. No default route at all is fine (nothing routes elsewhere).
  - `in scope: HomeLab`
  - `HomeLab? not in scope list`
  - `192.168.5.7 not in 192.168.1.0/24`. For an SSID with several CIDRs it lists them all; with several IPs it shows the first.
- `ScopeClient(cfg, run=…)` has `fetch() -> Scope`. It never raises: errors become out of scope. A third `Poller` polls it every **2 s**.

### 3.2 Enforced Ragnar config

`deck/config/enforced.json` gains `"manual_mode": true` and `"enable_attacks": false`. `deck/bin/ragnar-entry.sh` already writes enforced keys over `shared_config.json` on every start. Ragnar copies config keys onto `shared_data` (`shared.py:1787`), and its main loop starts the orchestrator only while `manual_mode` is false (`headlessRagnar.py:75`). So Ragnar boots asleep. Its orchestrator skips every attack action while `enable_attacks` is false (`orchestrator.py:498-507`), and scans still run.

### 3.3 UI scope gate (`app.py`, `actions.py`)

- **A (Resume Ragnar):** if `scope.in_scope` is false, no request is sent. The toast reads `Out of scope: <reason>`. Pausing with A is always allowed.
- **Leaving scope:**
  - When the scope snapshot goes from in scope to out of scope while Ragnar's `automation_enabled` is true, the UI submits **one** `ragnar.pause()` and shows the toast `Left scope: Ragnar paused`.
  - The same happens if the scope is out and Ragnar is seen running, for example after it was started from the dashboard. Each scope *epoch* triggers this at most once, so it never fires every poll.
  - It does **not** latch the emergency stop and does not touch pwnagotchi.
- **"Resume all"** (after an emergency stop) starts pwnagotchi as before. It resumes Ragnar **only if in scope**. If not, the toast reads `Ragnar stays paused: <reason>`, and the stop latch is still cleared.
- **Scope view:** the scope state goes into the view model as `vm.scope: Scope`.

### 3.4 Bottom bar and Ragnar panel (`views.py`)

The bar's left label `RAGNAR UNSCOPED` is replaced by:
- green `RAGNAR IN SCOPE: <ssid>`;
- red `RAGNAR OUT OF SCOPE (<ssid or no Wi-Fi>)`;
- red `SCOPE FILE MISSING` or `SCOPE FILE BROKEN`.

When the scope is out, the Ragnar panel (split and full views) shows one muted line under the stats. It is either `scope: <reason>`, or for a missing or broken file, `edit ~/runar-deck/scope.json (Desktop Mode)`. UI text stays ASCII plus `→` and `·`.

### 3.5 Quit pauses Ragnar (`app.py main()`)

In `finally`, after the window closes and before the workers shut down, the UI first cancels pending actions and drains the one in flight for up to 3 s (so a slow resume lands before the pause). It then calls `ragnar.pause_quick()` directly and ignores the result. The pause runs if Ragnar may be running: that covers a resume sent from A or "Resume all", as well as Ragnar seen running. It is skipped otherwise, to avoid a pointless wait when Ragnar is down. The worst case for the pause is about 5 s (connect 2 s plus read 3 s). SIGHUP (Desktop Mode terminal closed) is handled like SIGTERM: both only end the loop, so the `finally` still runs.

### 3.6 Emergency stop survives a re-plug or reboot

- **The flag file:** `~/.local/state/runar-deck/estop` (`/home/deck/.local/state/runar-deck/estop`). The env var `RUNAR_ESTOP_FLAG` overrides the path. Its content is the ISO time of the stop.
- **On emergency stop:** `Actions.latch()` also writes the flag, synchronously on the UI thread, before the steps start. The write is `mkdir -p` then an atomic write: tmp file, then rename.
  - If the write fails, the stop still runs.
  - The stop report then gets a first line `("persist stop flag", ActionResult(False, "<error>"))`, shown in red.
- **On a successful "Resume all":** the flag is removed *before* `start_service`, otherwise ExecCondition would block the start.
  - If the removal fails, the latch stays, no service start is attempted, and the toast reads `Could not clear stop flag: <error>`.
- **The quadlet:** `deck/quadlets/pwnagotchi.container` `[Service]` gains `ExecCondition=/usr/bin/test ! -e /home/deck/.local/state/runar-deck/estop`.
  - While the flag exists, the udev hot-plug start and any manual `systemctl start` are skipped. The unit shows as "condition failed", not "failed", so `Restart=on-failure` never loops.
- **At UI start-up:** if the flag exists, the UI starts already latched.
  - The banner reads `EMERGENCY STOP: STILL ACTIVE (since <time>)`, and the stop report is empty.
  - Start, then "Resume all", clears it as usual. A stop therefore survives a reboot and a UI restart.
  - The three stop steps are quietly re-run on the stop thread, because Ragnar or pwnagotchi may have been started meanwhile. Their results are not shown, and the banner keeps `STILL ACTIVE (since ...)`.
  - "Resume all" is refused until those steps finish.
- **While stopped:** a running Ragnar is paused whatever the scope.

### 3.7 "Resume all" race (from the Phase 3 final review)

`App` keeps the futures of in-flight stops (`_stop_futures`).
- **While any stop is running:**
  - "Resume all" is shown in the menu but greyed out, using the muted colour.
  - Choosing it gives the toast `Stop still running` and does nothing.
- **In `Actions.resume_all`:** a stop epoch that hasn't finished its steps also refuses, as a second guard. Actions records `stops_running`, a counter under its lock.

## 4. Failure handling

| Case | Behaviour |
|---|---|
| `iw` or `ip` missing, failing or slow (over 2 s) | `Link(None, ())`, so out of scope with reason "no Wi-Fi" |
| scope.json missing or broken | Out of scope, with the reason shown in red. Ragnar can't be resumed. |
| Ragnar unreachable when the auto-pause or quit-pause fires | The toast shows the failure, or nothing on quit. Ragnar's own boot default (paused) is the backstop. |
| Flag write fails | The stop still runs, and a red FAIL line is shown in the stop report. |
| Flag removal fails | Resume is refused and the latch stays. |
| The scope poller dies or goes stale for over 15 s | It counts as out of scope (fail closed). The A gate uses the latest snapshot's freshness. |

## 5. Testing

On the laptop, with pytest:
- **`scope.py`:**
  - every scope-file state (ok, missing, broken: bad JSON, missing key, bad CIDR, empty CIDR list);
  - `iw` and `ip` parsing from captured real output, including "Not connected." and tool errors and timeouts;
  - matching: SSID match with IP outside, IP inside with the wrong SSID, several IPs, several CIDRs.
- **App:**
  - the A gate in and out of scope;
  - a single auto-pause per leave, with no repeat while still out;
  - Ragnar seen running while out triggers one pause;
  - "Resume all" while out of scope, and while a stop is running;
  - start-up with the flag present;
  - the quit pause, called once and skipped if Ragnar was never seen.
- **Actions:** the flag is written on latch, the write-failure line appears, and it is removed before the service start on resume.
- **Enforced config:** a test reads `deck/config/enforced.json` and asserts `manual_mode: true` and `enable_attacks: false`.
- **Quadlet:** a test asserts the `ExecCondition=` line names the same path as the UI's default flag path.
- **Views:** the bar labels for each scope state. There is a pixel check that the red OUT OF SCOPE label shows.
- **Dev fakes:** `fake_backends.py` gains `--ssid NAME --ip ADDR`. It writes a tiny fake `iw`/`ip` pair into a temp `bin/`, prints a `PATH=…` prefix to use, and writes a matching `scope.json`, so in and out of scope can be shown on the laptop.

On the Deck (manual, added to the PLAN.md checklist):
- leave the network and watch Ragnar pause;
- reboot and check Ragnar is paused and the bar is correct;
- emergency stop, then re-plug the AC1L: `systemctl status pwnagotchi` shows the condition failed and the service stays down;
- "Resume all" brings it back.

## 6. Known limits (documented, not fixed here)

- Ragnar's own dashboard Start button bypasses the UI's scope gate. The UI pauses Ragnar again within 2 s *while the UI is running*. Patching Ragnar itself is left out so the fork stays upstream-clean.
- Wired (dock Ethernet) networks are never in scope in 4a: a default route through any interface other than wlan0 puts the Deck out of scope, and `enforced.json` sets `ethernet_scan_enabled: false`.
- Ragnar's dashboard can still override the network it scans (its scan-network setting), so a scan can be pointed at a subnet outside the listed CIDRs. The scope lock checks where the Deck is, not what Ragnar is told to scan.
- The flag lives in `/home/deck`, so deleting it by hand also clears the stop. That's intended: it's the manual override.

## 7. Files touched

```
deck/config/enforced.json          + manual_mode, enable_attacks
deck/config/scope.example.json     new
deck/quadlets/pwnagotchi.container + ExecCondition
deck/ui/runar_ui/config.py         + scope_file, scope_iface, estop_flag (env overrides)
deck/ui/runar_ui/scope.py          new
deck/ui/runar_ui/actions.py        flag write/remove, stops_running guard
deck/ui/runar_ui/app.py            scope poller, A gate, auto-pause, quit pause, start-latched, resume guard
deck/ui/runar_ui/model.py, views.py  scope in bar and panel, greyed menu item
deck/ui/runar_ui/dev/fake_backends.py  --ssid/--ip fakes
deck/ui/tests/...                  per section 5
```
