#!/usr/bin/env bash
# Move rootful podman's image storage from /var (tiny on SteamOS) to /home.
# Usage: sudo bash deck/scripts/podman-storage.sh
# Idempotent. Writes /etc/containers/storage.conf and containers.conf.d/, which
# survive SteamOS updates. Wipes what's in the old /var storage first (only do
# this before you have images you care about: the Runar-Deck ones rebuild).
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }

ROOT=/home/runar-containers
CONF=/etc/containers/storage.conf

if grep -qs "graphroot = \"$ROOT/storage\"" "$CONF"; then
  echo "== storage already on $ROOT"
else
  echo "== clearing the old storage in /var/lib/containers (frees the full /var)"
  podman system reset -f || true
  rm -rf /var/lib/containers/storage
  [ -e "$CONF" ] && cp -n "$CONF" "$CONF.runar-backup"
  mkdir -p /etc/containers
  cat > "$CONF" <<CONFEOF
# Runar-Deck: keep rootful podman storage on /home (big partition), not /var.
[storage]
driver = "overlay"
graphroot = "$ROOT/storage"
runroot = "/run/containers/storage"
CONFEOF
  echo "== wrote $CONF"
fi

mkdir -p "$ROOT/storage" "$ROOT/tmp"
mkdir -p /etc/containers/containers.conf.d
cat > /etc/containers/containers.conf.d/50-runar-deck.conf <<CONFEOF
# Runar-Deck: pulls and builds unpack in /home, not /var/tmp.
[engine]
image_copy_tmp_dir = "$ROOT/tmp"
CONFEOF

podman info --format 'graphroot: {{.Store.GraphRoot}}'
df -h "$ROOT" | tail -1 | awk '{print "free on /home: " $4}'
echo "Done. Now build with: sudo env TMPDIR=$ROOT/tmp podman build ..."
