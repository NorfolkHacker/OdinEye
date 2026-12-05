# OdinEye

[Ragnar](RAGNAR.md) and a Pwnagotchi on a **Steam Deck OLED** running SteamOS, with a controller UI you launch from Game Mode.

OdinEye used to be called Runar-Deck. Folders, services and code still use the `runar` name (`~/runar-deck`, `runar_ui`), so existing installs keep working.

> [!IMPORTANT]
> **Only use this on networks and hosts you own or have written permission to test.** Ragnar boots paused with brute-force and file-stealing switched off. It can only be resumed while the Deck is on a network you listed in `~/runar-deck/scope.json`. Pwnagotchi stays passive (no deauth or associate) unless you list targets in its `main.allowlist`.

## What you get

- **Ragnar** (network scanning and vulnerability assessment) in a podman container, started at boot. Its dashboard is at <http://localhost:8000> and only listens on the Deck itself.
- **Pwnagotchi** in a second container. It starts when the USB Wi-Fi adapter is plugged in, and its face is at <http://127.0.0.1:8090>.
- **OdinEye**, a gamepad UI added to Steam. It pauses and resumes both, runs scans, and has an emergency stop (hold Select for 3 s).
- **Scope lock.** Ragnar can only be resumed on the networks listed in `scope.json`. If the Deck leaves them, the UI pauses Ragnar within a couple of seconds.
- **Web scanners.** Nikto and sqlmap are built into the Ragnar image. ZAP runs from its Flatpak on the Deck, and Ragnar drives it.
- **Console mode.** `odineye stop` turns the Deck back into a plain games console until you run `odineye start`.

The Deck's own Wi-Fi card is never put into monitor mode. Pwnagotchi uses the external adapter only.

## What you need

- A Steam Deck (built and tested on the OLED) running SteamOS. Everything is set up from Desktop Mode. The tools run in containers, so no SteamOS packages are installed; only a few config files go in `/etc`.
- About 10 GB free in `/home` for the container images.
- A USB Wi-Fi adapter that supports monitor mode, for Pwnagotchi. Tested with the AC1L (`0bda:b812`).

## Install

```bash
mkdir -p ~/runar-deck
git clone https://github.com/NorfolkHacker/OdinEye.git ~/runar-deck/src
cd ~/runar-deck/src
bash deck/scripts/preflight.sh
```

Then follow the step-by-step guide: **[deck/README.md](deck/README.md)**.

## Keeping it running

After a reboot, a SteamOS update or a `git pull`, run this as `deck` (no `sudo`). It checks the install and repairs anything that's missing:

```bash
bash ~/runar-deck/src/deck/scripts/bringup.sh            # add --rebuild after a git pull
```

To switch OdinEye off and use the Deck as a plain console, and back again:

```bash
odineye stop        # add --game to also switch to Game Mode
odineye start
odineye status
```

If something is broken and `bringup.sh` can't fix it, rebuild from clean. It backs up your data first:

```bash
bash ~/runar-deck/src/deck/scripts/rebuild.sh            # --help for the options, including --restore
```

## Docs

| | |
|---|---|
| [deck/README.md](deck/README.md) | Install guide, controls, web scanners, console mode, recovery, updating, removing |
| [deck/docs/PLAN.md](deck/docs/PLAN.md) | Plan, on-Deck checks and what's next |
| [deck/docs/2026-12-01-deck-ui-design.md](deck/docs/2026-12-01-deck-ui-design.md) | Game Mode UI design |
| [deck/docs/2026-12-01-deck-safety-design.md](deck/docs/2026-12-01-deck-safety-design.md) | Scope lock and emergency stop design |
| [RAGNAR.md](RAGNAR.md) | Ragnar's own README: features, and its Raspberry Pi / server installs (not used on the Deck) |

## Credits

OdinEye is a fork of **[Ragnar](https://github.com/PierreGode/Ragnar)** by PierreGode, which is itself a fork of **[Bjorn](https://github.com/infinition/Bjorn)** by infinition. Pwnagotchi comes from [PierreGode/pwnagotchiworking](https://github.com/PierreGode/pwnagotchiworking), a derivative of [jayofelony's Pwnagotchi](https://github.com/jayofelony/pwnagotchi). The Steam Deck port (everything under `deck/`) is by NorfolkHacker. The full credits are in [RAGNAR.md](RAGNAR.md#-credits--attribution) and [docs/CREDITS.md](docs/CREDITS.md).

## License

MIT, with Ragnar's terms. See [LICENSE](LICENSE).
