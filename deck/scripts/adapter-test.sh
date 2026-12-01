#!/usr/bin/env bash
# Test a USB Wi-Fi adapter for Pwnagotchi suitability: monitor mode + injection.
# Usage: sudo bash adapter-test.sh <iface>   (find the USB adapter with: iw dev)
# Leaves every other interface alone and restores the tested one on exit.
set -u
IF="${1:-wlx7419f816c539}"
MON="mon0"

[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }
[ -e "/sys/class/net/$IF" ] || { echo "no interface $IF"; exit 1; }

missing=()
command -v iw >/dev/null || missing+=(iw)
command -v aireplay-ng >/dev/null || missing+=(aircrack-ng)
if [ ${#missing[@]} -gt 0 ]; then
  echo "== installing: ${missing[*]}"
  apt-get install -y "${missing[@]}" || exit 1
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

echo "== injection test on ch 1, 6, 11 (sends probe/test frames only, no deauth)"
for ch in 1 6 11; do
  iw dev "$MON" set channel "$ch" 2>/dev/null
  echo "-- channel $ch"
  timeout 40 aireplay-ng --test "$MON" 2>&1 | grep -E 'Injection|Found|%|No Answer|working' | head -8
done
echo "== done. Paste everything above back to Claude."
