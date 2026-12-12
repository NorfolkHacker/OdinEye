#!/usr/bin/env bash
# OdinEye: notice when the host setup in /etc has gone missing, which is what a
# SteamOS update can do (3.9.8 reset /etc/containers and /etc/udev/rules.d).
# Without those files Ragnar and pwnagotchi can't start at all.
#
# Runs at every login as the user unit odineye-check.service (installed by
# bringup.sh into ~/.config/systemd/user, which survives updates). It needs no
# root and changes nothing in /etc: repairing takes sudo, so that's left to
# bringup.sh. It only reports:
#   - writes ~/.local/state/runar-deck/host-reset (one problem per line), which
#     the Game Mode UI shows, or removes it when everything is in place;
#   - pops a desktop notification in Desktop Mode.
#
#   bash deck/scripts/check-host.sh          check and report
#   bash deck/scripts/check-host.sh --quiet  no notification, no output
# Exit status: 0 all in place (or console mode), 1 something is missing.
set -uo pipefail

REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../.." && pwd)"
# Overridable for the tests.
ETC="${ODINEYE_ETC:-/etc}"
STATE="${ODINEYE_STATE:-$HOME/.local/state/runar-deck}"
FLAG="$STATE/host-reset"
QUIET=0
[ "${1:-}" = "--quiet" ] && QUIET=1

# odineye stop: the user turned OdinEye off, so there is nothing to nag about.
if [ -e "$STATE/console" ]; then
  rm -f "$FLAG"
  exit 0
fi

problems=()

if ! grep -qs 'graphroot = "/home/runar-containers/storage"' "$ETC/containers/storage.conf"; then
  problems+=("podman storage setting missing (images can't be found)")
fi

# Missing vs. merely different: a different file usually means a git pull that
# bringup.sh hasn't installed yet, which is worth a nudge too.
check_file() {  # repo-file installed-file label
  if [ ! -e "$2" ]; then
    problems+=("$3 missing")
  elif ! cmp -s "$1" "$2"; then
    problems+=("$3 out of date")
  fi
}
check_file "$REPO/deck/quadlets/ragnar.container" "$ETC/containers/systemd/ragnar.container" "ragnar service"
check_file "$REPO/deck/quadlets/pwnagotchi.container" "$ETC/containers/systemd/pwnagotchi.container" "pwnagotchi service"
check_file "$REPO/deck/host/99-runar-pwnagotchi.rules" "$ETC/udev/rules.d/99-runar-pwnagotchi.rules" "adapter udev rule"
# The polkit rule (50-runar-deck.rules) can't be checked: /etc/polkit-1/rules.d
# is readable by root only.

if [ "${#problems[@]}" -eq 0 ]; then
  rm -f "$FLAG"
  [ "$QUIET" -eq 1 ] || echo "OdinEye host setup is in place."
  exit 0
fi

mkdir -p "$STATE"
printf '%s\n' "${problems[@]}" > "$FLAG.tmp" && mv -f "$FLAG.tmp" "$FLAG"

if [ "$QUIET" -eq 0 ]; then
  echo "OdinEye host setup needs repair (a SteamOS update can reset /etc):"
  printf '  - %s\n' "${problems[@]}"
  echo "Fix: bash ~/runar-deck/src/deck/scripts/bringup.sh"
  # Only shows in Desktop Mode; in Game Mode the OdinEye UI shows it instead.
  if command -v notify-send >/dev/null && [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    notify-send -a OdinEye -i dialog-warning "OdinEye needs repair" \
      "$(printf '%s\n' "${problems[@]}")
Run in Konsole: bash ~/runar-deck/src/deck/scripts/bringup.sh" 2>/dev/null || true
  fi
fi
exit 1
