#!/usr/bin/env bash
# Runar-Deck pwnagotchi container: pick the USB adapter, bring up mon0, run
# bettercap (API on 127.0.0.1:8081), then pwnagotchi (face on 127.0.0.1:8080).
# On stop, mon0 is removed and the adapter handed back.
set -uo pipefail

log() { echo "[runar-pwn] $*"; }

is_usb_wifi() {
    [ -d "/sys/class/net/$1/wireless" ] || [ -e "/sys/class/net/$1/phy80211" ] || return 1
    readlink -f "/sys/class/net/$1/device" | grep -q '/usb[0-9]*/'
}

# ── station interface: PWN_STA_IF, or the first USB Wi-Fi adapter ──────────
STA_IF="${PWN_STA_IF:-}"
if [ -z "$STA_IF" ]; then
    for path in /sys/class/net/*; do
        n="$(basename "$path")"
        [ "$n" = mon0 ] && continue
        if is_usb_wifi "$n"; then STA_IF="$n"; break; fi
    done
fi
if [ -z "$STA_IF" ] || [ ! -e "/sys/class/net/$STA_IF" ]; then
    # Clean exit, so Restart=on-failure doesn't loop while unplugged; udev starts us on plug-in.
    log "no USB Wi-Fi adapter found (PWN_STA_IF='${PWN_STA_IF:-}'); nothing to do."
    exit 0
fi
# Never put the Deck's own radio (PCIe ath11k) into monitor mode.
if ! is_usb_wifi "$STA_IF"; then
    log "FATAL: $STA_IF is not a USB adapter; refusing to use it for monitor mode."
    exit 1
fi
mkdir -p /run/runar
echo "$STA_IF" > /run/runar/sta_if
log "adapter: $STA_IF ($(basename "$(readlink -f "/sys/class/net/$STA_IF/device/driver")"))"

# ── config ──────────────────────────────────────────────────────────────────
mkdir -p /etc/pwnagotchi/{conf.d,custom_plugins,handshakes,log}
cp /opt/deck/config.toml /etc/pwnagotchi/config.toml

# ── run ─────────────────────────────────────────────────────────────────────
BCAP_PID=""; PWN_PID=""
cleanup() {
    trap - TERM INT EXIT
    log "stopping"
    [ -n "$PWN_PID" ] && kill "$PWN_PID" 2>/dev/null
    [ -n "$BCAP_PID" ] && kill "$BCAP_PID" 2>/dev/null
    wait 2>/dev/null
    /usr/local/bin/monstop
}
trap cleanup TERM INT EXIT

/usr/local/bin/monstart || { log "FATAL: could not create mon0 on $STA_IF"; exit 1; }

bettercap -no-colors -caplet deck-pwnagotchi -iface mon0 \
    >>/etc/pwnagotchi/log/bettercap.log 2>&1 &
BCAP_PID=$!

for _ in $(seq 60); do
    curl -fs -u pwnagotchi:pwnagotchi http://127.0.0.1:8081/api/session >/dev/null && break
    kill -0 "$BCAP_PID" 2>/dev/null || { log "FATAL: bettercap exited, see log/bettercap.log"; exit 1; }
    sleep 1
done
log "bettercap API up"

pwnagotchi "$@" &
PWN_PID=$!

# Exit (and let systemd restart us) as soon as either process dies.
wait -n "$BCAP_PID" "$PWN_PID"
log "a child exited ($?)"
exit 1
