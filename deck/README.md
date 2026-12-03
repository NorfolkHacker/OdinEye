# Runar-Deck: install on the Steam Deck

Ragnar and a Pwnagotchi on a Steam Deck OLED (SteamOS), with a controller UI in Game Mode.

- **Plan and checklists:** `deck/docs/PLAN.md`
- **Designs:** `deck/docs/2026-12-01-deck-ui-design.md` and `deck/docs/2026-12-01-deck-safety-design.md`

> **Only use this on networks and hosts you own or have written permission to test.** Ragnar boots paused with brute-force and file-stealing switched off. It can only be resumed while the Deck is on a network you listed in `~/runar-deck/scope.json`. Pwnagotchi stays passive (no deauth or associate) unless you list targets in its `main.allowlist`.

All the commands below run in **Desktop Mode → Konsole**, as the `deck` user. `sudo` asks for your password.

## 0. One-time setup

If you've never set a password:

```bash
passwd
```

Check the tools are there. All three ship with SteamOS:

```bash
podman --version && git --version && iw --version
```

## 1. Download

```bash
mkdir -p ~/runar-deck
git clone https://github.com/NorfolkHacker/ragnar-deck.git ~/runar-deck/src
cd ~/runar-deck/src
```

The quadlets expect the code at exactly `~/runar-deck/src`, so don't move it.

Then check the Deck has everything the install needs. This installs nothing. Every `apt-get` in this repo runs inside the Debian-based containers, never on SteamOS:

```bash
bash deck/scripts/preflight.sh
```

Every line should say `ok`. If any says `FAIL`, stop and fix that first.

SteamOS's `/var` partition is only a few hundred MB, and that's where podman keeps images by default. The builds need about 10 GB, so move podman's storage to `/home` once. This wipes the old `/var` storage, which only holds the partial download for now:

```bash
sudo bash deck/scripts/podman-storage.sh
```

## 2. Check the USB Wi-Fi adapter

Plug in the AC1L, then:

```bash
lsusb          # the AC1L shows as 0bda:b812
iw dev         # note its interface name (wlx… or wlan1)
sudo bash deck/scripts/adapter-test.sh <that-interface>
```

The script tests monitor mode, then injection. SteamOS doesn't ship `aircrack-ng` and its system is read-only, so the script runs the injection test in a temporary Debian container (podman pulls about 100 MB the first time) and leaves the host untouched. Monitor mode passing is enough to carry on.

## 3. Ragnar (container)

```bash
sudo env TMPDIR=/home/runar-containers/tmp podman build -t localhost/ragnar:deck -f Dockerfile .
mkdir -p ~/runar-deck/ragnar/{data,config,certs}
sudo mkdir -p /etc/containers/systemd
sudo cp deck/quadlets/ragnar.container /etc/containers/systemd/
sudo systemctl daemon-reload
sudo systemctl start ragnar
```

Check it at <http://localhost:8000>. It only listens on the Deck itself, and it starts **paused**.

## 4. Pwnagotchi (container, starts when the adapter is plugged in)

```bash
sudo env TMPDIR=/home/runar-containers/tmp podman build -t localhost/pwnagotchi:deck deck/pwnagotchi
mkdir -p ~/runar-deck/pwnagotchi
sudo cp deck/quadlets/pwnagotchi.container /etc/containers/systemd/
sudo cp deck/host/99-runar-pwnagotchi.rules /etc/udev/rules.d/
sudo udevadm control --reload
sudo systemctl daemon-reload
```

Unplug the AC1L, then plug it back in. `systemctl status pwnagotchi` should show it running, with its face at <http://127.0.0.1:8090>.

To let it attack your own test AP, create `~/runar-deck/pwnagotchi/conf.d/scope.toml`. The example is at the top of `deck/pwnagotchi/config.toml`.

## 5. Scope: which networks Ragnar may work on

```bash
cp deck/config/scope.example.json ~/runar-deck/scope.json
nano ~/runar-deck/scope.json     # your SSID(s) and their IP range(s)
```

`iw dev wlan0 link` shows the SSID, and `ip -4 addr show wlan0` shows your IP address.

## 6. The Game Mode UI

```bash
deck/ui/install-ui.sh
```

The script:
- creates a Python venv in `~/runar-deck/ui-venv`;
- adds **Runar-Deck** to Steam with its own library art;
- installs a small polkit rule (it asks for sudo) so the UI can stop and start pwnagotchi.

Restart Steam if the art doesn't show, then run `deck/ui/install-ui.sh --art`.

Switch to **Game Mode** and launch **Runar-Deck**. The controls:

| Button | Does |
|---|---|
| A | Pause or resume Ragnar (resume only in scope) |
| B | Pause or resume pwnagotchi recon |
| X, L1, R1 | Switch views |
| Y | Network scan |
| Start | Menu (Resume all, Ragnar dashboard, Restart pwnagotchi, Quit) |
| Select, held for 3 s | **Emergency stop**: pauses Ragnar, turns recon off and stops pwnagotchi. It survives a re-plug and a reboot until you choose Start → Resume all. |

## 7. Checks on the Deck

Work through the **Check** items for Phases 1–3 and the **4a on-Deck checks** in `deck/docs/PLAN.md`.

## After a reboot or a SteamOS update

Everything should come back on its own: Ragnar starts at boot, and pwnagotchi starts when the adapter is plugged in. To check, and repair anything a SteamOS update reset:

```bash
bash ~/runar-deck/src/deck/scripts/bringup.sh
```

Run it as `deck`, without `sudo`. It asks for your password once, fixes only what's missing (storage, images, quadlets, udev rule, UI), starts the services and checks they answer. After a `git pull`, add `--rebuild` to rebuild both images.

## Updating

```bash
cd ~/runar-deck/src && git pull
sudo env TMPDIR=/home/runar-containers/tmp podman build -t localhost/ragnar:deck -f Dockerfile .
sudo env TMPDIR=/home/runar-containers/tmp podman build -t localhost/pwnagotchi:deck deck/pwnagotchi
sudo cp deck/quadlets/*.container /etc/containers/systemd/ && sudo systemctl daemon-reload
sudo systemctl restart ragnar
deck/ui/install-ui.sh
```

## Removing

```bash
deck/ui/install-ui.sh --uninstall
sudo systemctl stop ragnar pwnagotchi
sudo rm /etc/containers/systemd/{ragnar,pwnagotchi}.container /etc/udev/rules.d/99-runar-pwnagotchi.rules
sudo systemctl daemon-reload && sudo udevadm control --reload
```

Your data stays in `~/runar-deck/` until you delete it.
