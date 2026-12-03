#!/usr/bin/env bash
# Runar-Deck: check everything is in place and running, and repair what isn't.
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

echo "== services"
# Ragnar: (re)start if it is down, or if its image was just rebuilt.
if [[ " ${REBUILT[*]} " == *" ragnar "* ]] || ! systemctl is-active -q ragnar; then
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
    if curl -s -o /dev/null --max-time 2 "$2"; then ok "$1 answering at $2"; return 0; fi
    sleep 2
  done
  warn "$1 not answering at $2: see journalctl -u ${1%% *} -n 50"
  return 1
}
HEALTHY=1
wait_http "ragnar dashboard" http://127.0.0.1:8000/ || HEALTHY=0
if [ "$PWN_EXPECTED" -eq 1 ]; then
  wait_http "pwnagotchi face" http://127.0.0.1:8090/ || HEALTHY=0
fi

echo
if [ "$HEALTHY" -eq 1 ]; then
  echo "Runar-Deck is up. Launch Runar-Deck from Game Mode."
else
  echo "Something didn't come up: check the WARN lines above, and paste them to Claude."
  exit 1
fi
