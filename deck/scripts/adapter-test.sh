#!/usr/bin/env bash
# Test a USB Wi-Fi adapter for Pwnagotchi suitability: monitor mode + injection.
# Usage: sudo bash adapter-test.sh <iface>   (find the USB adapter with: iw dev)
# Leaves every other interface alone and restores the tested one on exit.
set -u
IF="${1:-wlx7419f816c539}"
MON="mon0"

[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }
[ -e "/sys/class/net/$IF" ] || { echo "no interface $IF"; exit 1; }

command -v iw >/dev/null || { echo "iw not found (it ships with SteamOS; on other distros install iw)"; exit 1; }
# SteamOS's system is read-only and has no apt, so never install on the host.
# If aireplay-ng isn't here, run the injection test in a throwaway Debian container.
if command -v aireplay-ng >/dev/null; then
  INJECT=host
elif command -v podman >/dev/null; then
  INJECT=podman
else
  INJECT=none
fi

PHY=$(basename "$(readlink -f /sys/class/net/$IF/phy80211)")
DRV=$(basename "$(readlink /sys/class/net/$IF/device/driver)")
echo "== $IF  phy=$PHY  driver=$DRV  kernel=$(uname -r)"

cleanup() {
  echo "== restoring $IF"
  # only delete a separate monitor vif, never the adapter's own interface
  [ "$MON" != "$IF" ] && iw dev "$MON" del 2>/dev/null
  [ -e "/sys/class/net/$IF" ] || iw phy "$PHY" interface add "$IF" type managed 2>/dev/null
  ip link set "$IF" down 2>/dev/null
  iw dev "$IF" set type managed 2>/dev/null
  ip link set "$IF" up 2>/dev/null
  command -v nmcli >/dev/null && nmcli dev set "$IF" managed yes 2>/dev/null
}
trap cleanup EXIT

echo "== supported interface modes"
iw phy "$PHY" info | sed -n '/Supported interface modes/,/Band\|valid interface/p' | head -12
iw phy "$PHY" info | grep -q '\* monitor' && echo "MONITOR: listed" || echo "MONITOR: NOT listed"

command -v nmcli >/dev/null && nmcli dev set "$IF" managed no 2>/dev/null

echo "== switching $IF to monitor mode"
ip link set "$IF" down
if iw dev "$IF" set type monitor && ip link set "$IF" up; then
  MON="$IF"
  echo "MONITOR: OK ($IF in monitor mode)"
else
  echo "set type failed, trying a separate vif $MON"
  ip link set "$IF" up
  iw phy "$PHY" interface add "$MON" type monitor && ip link set "$MON" up \
    && echo "MONITOR: OK ($MON)" || { echo "MONITOR: FAILED"; exit 1; }
fi
iw dev "$MON" info | grep -E 'type|channel'

INJECT_LOOP='for ch in 1 6 11; do
  iw dev "$MON" set channel "$ch" 2>/dev/null
  echo "-- channel $ch"
  timeout 40 aireplay-ng --test "$MON" 2>&1 | grep -E "Injection|Found|%|No Answer|working" | head -8
done'

echo "== injection test on ch 1, 6, 11 (sends probe/test frames only, no deauth)"
case "$INJECT" in
  host)
    MON="$MON" bash -c "$INJECT_LOOP" ;;
  podman)
    echo "(aircrack-ng not on the host: running it in a temporary debian container, first run downloads ~100 MB)"
    podman run --rm --net=host --privileged -e MON="$MON" docker.io/library/debian:bookworm-slim \
      bash -c "apt-get update -qq >/dev/null && apt-get install -y -qq --no-install-recommends aircrack-ng iw >/dev/null && $INJECT_LOOP" \
      || echo "INJECTION: container run failed (monitor mode result above still counts)" ;;
  *)
    echo "INJECTION: skipped (no aireplay-ng and no podman). Monitor mode passing is enough to carry on." ;;
esac
echo "== done. Paste everything above back to Claude."
