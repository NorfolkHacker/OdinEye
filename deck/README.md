# OdinEye: install on the Steam Deck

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
git clone https://github.com/NorfolkHacker/OdinEye.git ~/runar-deck/src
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

**If the adapter resets.** The AC1L sometimes drops off the USB bus and reconnects (the kernel log shows `rtw88_8822bu ... usb write 1 fail, status: -71`). That deletes `mon0`. The container notices within about 10 s, logs `mon0 disappeared (adapter reset or unplugged); restarting`, and exits. systemd restarts it 15 s later with a new `mon0`. Until then, B in the UI fails with `module wifi is not running`. If it doesn't come back by itself (for example, on an image built before this check was added), use Start → Restart pwnagotchi or `sudo systemctl restart pwnagotchi`. Check with `ip -br link show mon0` and `journalctl -u pwnagotchi -n 20`. If it happens often, move the adapter to another port or reseat it.

After changing anything in `deck/pwnagotchi/`, rebuild the image and restart:

```bash
sudo env TMPDIR=/home/runar-containers/tmp podman build -t localhost/pwnagotchi:deck deck/pwnagotchi
sudo systemctl restart pwnagotchi
```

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
- adds **OdinEye** to Steam with its own library art;
- installs a small polkit rule (it asks for sudo) so the UI can stop and start pwnagotchi.

Restart Steam if the art doesn't show, then run `deck/ui/install-ui.sh --art`.

Switch to **Game Mode** and launch **OdinEye**. The controls:

| Button | Does |
|---|---|
| A | Pause or resume Ragnar (resume only in scope) |
| B | Pause or resume pwnagotchi recon |
| X, L1, R1 | Switch views |
| Y | Network scan |
| Start | Menu (Resume all, Ragnar dashboard, Restart pwnagotchi, Quit) |
| Select, held for 3 s | **Emergency stop**: pauses Ragnar, turns recon off and stops pwnagotchi. It survives a re-plug and a reboot until you choose Start → Resume all. |

## 7. Web scanners: Nikto, sqlmap and ZAP

Nikto (with HTTPS support) and sqlmap are built into the Ragnar image, so there's nothing to install. Ragnar runs in a container and can't see tools installed on SteamOS itself (Flatpaks, `~/.local/bin`, git clones), so don't install them on the Deck for Ragnar's sake.

ZAP is too big for the image. Install the Flatpak on the Deck instead:

```bash
flatpak install flathub org.zaproxy.ZAP
bash deck/scripts/bringup.sh
```

`bringup.sh` then runs ZAP headless as the user service `odineye-zap`, on `127.0.0.1:8095` with a random API key, and points Ragnar at it. The key is stored in `~/runar-deck/ragnar/config/zap_remote.env`. Check it with `systemctl --user status odineye-zap`. ZAP can use up to a quarter of the Deck's RAM, so `odineye stop` (below) shuts it down along with everything else.

## 8. Checks on the Deck

Work through the **Check** items for Phases 1–3 and the **4a on-Deck checks** in `deck/docs/PLAN.md`.

## Back to a plain console: `odineye stop` / `odineye start`

`bringup.sh` installs an `odineye` command. Run it from Konsole (or over SSH):

```bash
odineye stop          # stop Ragnar, ZAP and pwnagotchi, and keep them off
odineye stop --game   # ... and switch to Game Mode
odineye status        # what is running, and which mode the Deck is in
odineye start         # bring everything back (runs bringup.sh)
```

`odineye stop` puts the Deck in **console mode**. Nothing restarts at boot, and plugging in the USB adapter doesn't wake pwnagotchi, until you run `odineye start`. It only stops things: your data, images and settings stay as they are, and the Deck's own Wi-Fi is never touched. This is separate from the UI's emergency stop, which still works the same way.

## After a reboot or a SteamOS update

Everything should come back on its own: Ragnar starts at boot, and pwnagotchi starts when the adapter is plugged in. To check, and repair anything a SteamOS update reset:

```bash
bash ~/runar-deck/src/deck/scripts/bringup.sh
```

Run it as `deck`, without `sudo`. It asks for your password once, fixes only what's missing (storage, images, quadlets, udev rule, UI), starts the services and checks they answer. After a `git pull`, add `--rebuild` to rebuild both images.

SteamOS updates don't always keep `/etc`: 3.9.8 reset `/etc/containers` and `/etc/udev/rules.d`, and Ragnar and pwnagotchi then can't start at all. So `bringup.sh` also installs a small login check, `odineye-check.service` (a user unit, which survives updates). At every login it looks for those files and, if any are missing or out of date:

- the Game Mode UI shows **"Setup reset (SteamOS update?): run bringup.sh"** in place of the usual "unreachable" note;
- Desktop Mode shows a notification;
- `odineye status` lists what's missing.

It needs no password and changes nothing itself: run `bringup.sh` above to repair, which also clears the notice. To check by hand: `bash ~/runar-deck/src/deck/scripts/check-host.sh`.

## When something is broken: `rebuild.sh`

If `bringup.sh` can't fix it, rebuild from clean:

```bash
bash ~/runar-deck/src/deck/scripts/rebuild.sh
```

It backs up your data to `~/runar-deck-backups/` (keeping the newest 5), rebuilds both images with no cache from a freshly pulled base image, reinstalls the quadlets, udev rule and UI, then runs `bringup.sh`. It builds the new images before removing the old ones, so a failed build (with no internet, say) leaves OdinEye as it was.

| Option | Does |
|---|---|
| `--update` | `git pull` first |
| `--reset-repo` | The code itself is broken: stashes your local changes (`git stash list`) and resets to `origin/main` |
| `--list` | Lists the data backups |
| `--restore FILE` | Puts a backup back. Backs up the current data first, and keeps what it replaced as `*.before-restore-*` |

If even `git` can't read the repo, move `~/runar-deck/src` aside, re-clone it (step 1), and run `rebuild.sh`. Your data in `~/runar-deck/` isn't part of the repo.

## Updating

```bash
cd ~/runar-deck/src && git pull
bash deck/scripts/bringup.sh --rebuild
```

`bringup.sh --rebuild` rebuilds both images, reinstalls the quadlets, udev rule, ZAP service and `odineye` command if they changed (and the UI if it is missing) and restarts the services. In console mode it rebuilds but starts nothing: run `odineye start` when you want OdinEye back.

## Removing

```bash
deck/ui/install-ui.sh --uninstall
systemctl --user disable --now odineye-zap odineye-check
rm -f ~/.config/systemd/user/{odineye-zap,odineye-check}.service ~/.local/bin/odineye ~/.local/state/runar-deck/host-reset
sudo systemctl stop ragnar pwnagotchi
sudo rm /etc/containers/systemd/{ragnar,pwnagotchi}.container /etc/udev/rules.d/99-runar-pwnagotchi.rules
sudo systemctl daemon-reload && sudo udevadm control --reload
```

Your data stays in `~/runar-deck/` until you delete it.
