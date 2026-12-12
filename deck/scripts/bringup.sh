#!/usr/bin/env bash
# OdinEye: check everything is in place and running, and repair what isn't.
# Safe to run any time: after a reboot, after a SteamOS update (which can reset
# /etc), or after a git pull. Only does what is missing or out of date.
#
#   bash deck/scripts/bringup.sh            check, repair, start
#   bash deck/scripts/bringup.sh --rebuild  also rebuild both images (after a git pull)
#
# Run as the deck user, not with sudo: it asks for your password once.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DATA="$HOME/runar-deck"
TMP=/home/runar-containers/tmp
ESTOP="$HOME/.local/state/runar-deck/estop"
CONSOLE="$HOME/.local/state/runar-deck/console"   # set by: odineye stop
ZAP_FLATPAK=/var/lib/flatpak/exports/bin/org.zaproxy.ZAP
ZAP_ENV="$DATA/ragnar/config/zap_remote.env"
ZAP_PORT=8095
ADAPTER="0bda:b812"   # the AC1L, as in deck/host/99-runar-pwnagotchi.rules
REBUILD=0
[ "${1:-}" = "--rebuild" ] && REBUILD=1

ok()   { printf '  ok    %s\n' "$*"; }
fix()  { printf '  FIX   %s\n' "$*"; }
warn() { printf '  WARN  %s\n' "$*"; }
die()  { printf '  FAIL  %s\n' "$*"; exit 1; }

[ "$(id -u)" -ne 0 ] || die "run as the deck user, without sudo"
[ "$REPO" = "$DATA/src" ] || die "the repo must be at $DATA/src (it is at $REPO)"
cd "$REPO"
sudo -v || die "sudo needs your password (set one with: passwd)"
# Keep sudo alive through the long builds.
while sleep 50; do sudo -n true 2>/dev/null || exit; done & SUDO_KEEPALIVE=$!
trap 'kill $SUDO_KEEPALIVE 2>/dev/null' EXIT

# Copy $1 to $2 if it differs; returns 0 if it changed something.
install_if_changed() {
  if sudo cmp -s "$1" "$2" 2>/dev/null; then return 1; fi
  sudo install -D -m 0644 "$1" "$2"
}

echo "== podman storage"
if grep -qs 'graphroot = "/home/runar-containers/storage"' /etc/containers/storage.conf; then
  ok "images live on /home"
else
  fix "moving podman storage to /home"
  sudo bash deck/scripts/podman-storage.sh
fi

echo "== images"
build() {
  sudo env TMPDIR="$TMP" podman build -t "localhost/$1:deck" "${@:2}"
}
REBUILT=()
for img in ragnar pwnagotchi; do
  if [ "$REBUILD" -eq 0 ] && sudo podman image exists "localhost/$img:deck"; then
    ok "$img image present"
    continue
  fi
  fix "building $img (takes a while)"
  case $img in
    ragnar) build ragnar -f Dockerfile . ;;
    pwnagotchi) build pwnagotchi deck/pwnagotchi ;;
  esac
  REBUILT+=("$img")
done

echo "== host files"
RELOAD=0
for q in ragnar pwnagotchi; do
  if install_if_changed "deck/quadlets/$q.container" "/etc/containers/systemd/$q.container"; then
    fix "installed $q.container"; RELOAD=1
  else
    ok "$q.container up to date"
  fi
done
if install_if_changed deck/host/99-runar-pwnagotchi.rules /etc/udev/rules.d/99-runar-pwnagotchi.rules; then
  fix "installed udev rule"; sudo udevadm control --reload
else
  ok "udev rule up to date"
fi
if [ "$RELOAD" -eq 1 ]; then sudo systemctl daemon-reload; fi

# The login check that spots a SteamOS update wiping the files above. It lives
# in ~/.config/systemd/user, which survives updates, and needs no sudo.
unit="$HOME/.config/systemd/user/odineye-check.service"
if cmp -s deck/host/odineye-check.service "$unit"; then
  ok "login check up to date"
else
  fix "installing login check (odineye-check.service)"
  install -D -m 0644 deck/host/odineye-check.service "$unit"
  systemctl --user daemon-reload
  systemctl --user reenable -q odineye-check 2>/dev/null || true
fi
systemctl --user enable -q odineye-check 2>/dev/null || true
if bash deck/scripts/check-host.sh --quiet; then
  ok "host setup complete (repair notice cleared)"
else
  warn "host setup still incomplete: $(paste -sd ';' "$HOME/.local/state/runar-deck/host-reset" 2>/dev/null)"
fi

mkdir -p "$DATA"/ragnar/{data,config,certs} "$DATA/pwnagotchi"
if [ -s "$DATA/scope.json" ]; then
  ok "scope.json present"
else
  warn "no $DATA/scope.json: Ragnar can't be resumed anywhere (README step 5)"
fi

echo "== Game Mode UI"
if [ -x "$DATA/ui-venv/bin/runar-deck" ] && sudo cmp -s deck/host/50-runar-deck.rules /etc/polkit-1/rules.d/50-runar-deck.rules; then
  ok "UI installed"
else
  fix "installing UI"
  deck/ui/install-ui.sh
fi

echo "== ZAP (Flatpak, driven by Ragnar over 127.0.0.1:$ZAP_PORT)"
ZAP_CHANGED=0
ZAP_EXPECTED=0
if [ -x "$ZAP_FLATPAK" ]; then
  if [ -s "$ZAP_ENV" ]; then
    ok "ZAP settings present"
  else
    fix "writing ZAP settings with a new API key"
    key=$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')
    ( umask 077
      printf 'ODINEYE_ZAP_PORT=%s\nRAGNAR_ZAP_REMOTE_URL=http://127.0.0.1:%s\nRAGNAR_ZAP_REMOTE_KEY=%s\n' \
        "$ZAP_PORT" "$ZAP_PORT" "$key" > "$ZAP_ENV" )
    ZAP_CHANGED=1
  fi
  unit="$HOME/.config/systemd/user/odineye-zap.service"
  if cmp -s deck/zap/odineye-zap.service "$unit"; then
    ok "ZAP service up to date"
  else
    fix "installing ZAP service"
    install -D -m 0644 deck/zap/odineye-zap.service "$unit"
    systemctl --user daemon-reload
    ZAP_CHANGED=1
  fi
  systemctl --user enable -q odineye-zap 2>/dev/null || true
  ZAP_EXPECTED=1
else
  warn "ZAP Flatpak not installed: Adv Scan runs without ZAP (flatpak install flathub org.zaproxy.ZAP, then re-run)"
fi

echo "== odineye command"
mkdir -p "$HOME/.local/bin"
if [ "$(readlink -f "$HOME/.local/bin/odineye" 2>/dev/null)" = "$REPO/deck/scripts/odineye.sh" ]; then
  ok "odineye in ~/.local/bin"
else
  fix "linking odineye into ~/.local/bin"
  ln -sfn "$REPO/deck/scripts/odineye.sh" "$HOME/.local/bin/odineye"
fi

echo "== services"
if [ -e "$CONSOLE" ]; then
  warn "console mode is on (odineye stop): nothing started. Run: odineye start"
  exit 0
fi
if [ "$ZAP_EXPECTED" -eq 1 ]; then
  if [ "$ZAP_CHANGED" -eq 1 ] || ! systemctl --user is-active -q odineye-zap; then
    fix "starting ZAP"; systemctl --user restart odineye-zap
  else
    ok "ZAP running"
  fi
fi
# Ragnar: (re)start if it is down, or if its image was just rebuilt.
# Also after new ZAP settings: Ragnar reads them only when its container starts.
if [[ " ${REBUILT[*]} " == *" ragnar "* ]] || [ "$ZAP_CHANGED" -eq 1 ] || ! systemctl is-active -q ragnar; then
  fix "starting ragnar"; sudo systemctl restart ragnar
else
  ok "ragnar running"
fi

PWN_EXPECTED=0
if [ -e "$ESTOP" ]; then
  warn "emergency stop is on: pwnagotchi stays off until Start -> Resume all in the UI"
elif ! lsusb -d "$ADAPTER" >/dev/null 2>&1; then
  warn "USB Wi-Fi adapter ($ADAPTER) not plugged in: pwnagotchi starts when you plug it in"
elif [[ " ${REBUILT[*]} " == *" pwnagotchi "* ]] || ! systemctl is-active -q pwnagotchi; then
  fix "starting pwnagotchi"; sudo systemctl restart pwnagotchi; PWN_EXPECTED=1
else
  ok "pwnagotchi running"; PWN_EXPECTED=1
fi

echo "== health (waiting up to 90 s)"
wait_http() {  # name url
  for _ in $(seq 45); do
    if curl -s -o /dev/null --max-time 2 "$2"; then ok "$1 answering at ${2%%\?*}"; return 0; fi
    sleep 2
  done
  local unit=${1%% *} scope=""
  [ "$unit" = odineye-zap ] && scope="--user "
  warn "$1 not answering on ${2%%\?*}: see journalctl ${scope}-u $unit -n 50"
  return 1
}
HEALTHY=1
wait_http "ragnar dashboard" http://127.0.0.1:8000/ || HEALTHY=0
if [ "$PWN_EXPECTED" -eq 1 ]; then
  wait_http "pwnagotchi face" http://127.0.0.1:8090/ || HEALTHY=0
fi
if [ "$ZAP_EXPECTED" -eq 1 ]; then
  key=$(sed -n 's/^RAGNAR_ZAP_REMOTE_KEY=//p' "$ZAP_ENV")
  wait_http "odineye-zap" "http://127.0.0.1:$ZAP_PORT/JSON/core/view/version/?apikey=$key" || HEALTHY=0
fi

echo
if [ "$HEALTHY" -eq 1 ]; then
  echo "OdinEye is up. Launch OdinEye from Game Mode."
else
  echo "Something didn't come up: check the WARN lines above, and paste them to Claude."
  exit 1
fi
