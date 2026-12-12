#!/usr/bin/env bash
# OdinEye on/off switch: turn the Deck back into a plain games console, or
# bring OdinEye back up. Installed as `odineye` in ~/.local/bin by bringup.sh.
#
#   odineye stop [--game]   console mode: stop Ragnar, ZAP and pwnagotchi, tidy
#                           the USB adapter, and keep them off across reboots and
#                           adapter re-plugs. --game also switches to Game Mode.
#   odineye start [--rebuild]
#                           leave console mode and bring everything up (runs
#                           bringup.sh, which also repairs anything missing).
#   odineye status          what is running, and which mode the Deck is in.
#
# Run as the deck user, not with sudo: it asks for your password when needed.
# Your data in ~/runar-deck is never touched.
set -uo pipefail

SELF="$(readlink -f "${BASH_SOURCE[0]}")"
REPO="$(cd "$(dirname "$SELF")/../.." && pwd)"
STATE="$HOME/.local/state/runar-deck"
CONSOLE="$STATE/console"
ESTOP="$STATE/estop"
UI_BIN="$HOME/runar-deck/ui-venv/bin/runar-deck"

ok()   { printf '  ok    %s\n' "$*"; }
fix()  { printf '  FIX   %s\n' "$*"; }
warn() { printf '  WARN  %s\n' "$*"; }
die()  { printf '  FAIL  %s\n' "$*"; exit 1; }

usage() { sed -n '2,14p' "$SELF" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

[ "$(id -u)" -ne 0 ] || die "run as the deck user, without sudo"

# active [--user] unit / state_of [--user] unit: the unit name is the last arg.
active() { systemctl "${@:1:$#-1}" is-active -q "${@: -1}" 2>/dev/null; }

state_of() {
  local s; s=$(systemctl "${@:1:$#-1}" is-active "${@: -1}" 2>/dev/null); echo "${s:-unknown}"
}

cmd_status() {
  echo "== mode"
  if [ -e "$CONSOLE" ]; then
    echo "  console mode: OdinEye is off and stays off (odineye start to undo)"
  else
    echo "  OdinEye mode: services start at boot / on adapter plug-in"
  fi
  [ -e "$ESTOP" ] && echo "  emergency stop is ON (clear it in the UI: Start -> Resume all)"
  if ! bash "$REPO/deck/scripts/check-host.sh" --quiet; then
    echo "  host setup needs repair (a SteamOS update can reset /etc): odineye start"
    sed 's/^/    - /' "$STATE/host-reset" 2>/dev/null
  fi
  echo "== services"
  printf '  %-12s %s\n' ragnar "$(state_of ragnar)"
  printf '  %-12s %s\n' pwnagotchi "$(state_of pwnagotchi)"
  printf '  %-12s %s\n' zap "$(state_of --user odineye-zap)"
  if pgrep -f "$UI_BIN" >/dev/null; then
    printf '  %-12s %s\n' ui running
  else
    printf '  %-12s %s\n' ui closed
  fi
  if ip link show mon0 >/dev/null 2>&1; then
    printf '  %-12s %s\n' mon0 "present (monitor interface on the USB adapter)"
  fi
}

cmd_stop() {
  local game=0
  for a in "$@"; do
    case $a in
      --game) game=1 ;;
      -h|--help) usage ;;
      *) die "unknown option: $a" ;;
    esac
  done

  echo "== console mode"
  mkdir -p "$STATE"
  touch "$CONSOLE"
  ok "flag set: nothing restarts at boot or on adapter plug-in"

  echo "== stopping OdinEye"
  if pgrep -f "$UI_BIN" >/dev/null; then
    pkill -f "$UI_BIN" && ok "closed the OdinEye UI"
  fi

  if active --user odineye-zap; then
    systemctl --user stop odineye-zap && ok "ZAP stopped"
  else
    ok "ZAP not running"
  fi

  if active pwnagotchi || active ragnar; then
    sudo -v || die "sudo needs your password (set one with: passwd)"
  fi
  for svc in pwnagotchi ragnar; do
    if active "$svc"; then
      if sudo systemctl stop "$svc"; then ok "$svc stopped"; else warn "$svc did not stop cleanly"; fi
    else
      ok "$svc not running"
    fi
  done

  # pwnagotchi removes mon0 itself on a clean stop; catch the case it didn't.
  if ip link show mon0 >/dev/null 2>&1; then
    sudo -v && sudo iw dev mon0 del 2>/dev/null && fix "removed leftover mon0"
    for dev in /sys/class/net/*; do
      n=${dev##*/}
      [ -d "$dev/wireless" ] && sudo ip link set "$n" up 2>/dev/null
    done
  fi
  ok "Deck Wi-Fi untouched (OdinEye only ever uses the USB adapter)"

  echo
  echo "The Deck is back to a plain console. OdinEye stays off until: odineye start"

  if [ "$game" -eq 1 ]; then
    # Same logic as the Desktop's "Return to Gaming Mode" icon. Only from a
    # Desktop Mode session: over SSH, or already in Game Mode, there's nothing to do.
    if [ "${XDG_CURRENT_DESKTOP:-}" != KDE ]; then
      ok "not in Desktop Mode, so no switch needed"
    elif [ "$(steamosctl get-default-login-mode 2>/dev/null)" = desktop ]; then
      echo "Switching to Game Mode..."
      steamosctl switch-to-game-mode
    else
      echo "Switching to Game Mode..."
      qdbus org.kde.Shutdown /Shutdown org.kde.Shutdown.logout
    fi
  fi
}

cmd_start() {
  for a in "$@"; do
    case $a in
      --rebuild) ;;
      -h|--help) usage ;;
      *) die "unknown option: $a" ;;
    esac
  done
  if [ -e "$CONSOLE" ]; then
    rm -f "$CONSOLE"
    echo "== console mode off"
  fi
  exec bash "$REPO/deck/scripts/bringup.sh" "$@"
}

case "${1:-}" in
  stop)   shift; cmd_stop "$@" ;;
  start)  shift; cmd_start "$@" ;;
  status) cmd_status ;;
  -h|--help|help) usage ;;
  *) usage 1 ;;
esac
