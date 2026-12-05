#!/usr/bin/env bash
# OdinEye recovery: rebuild everything from clean when something has broken.
# Heavier than bringup.sh, which only repairs what is missing.
#
#   bash deck/scripts/rebuild.sh                 back up data, rebuild both images
#                                                from scratch (no cache, fresh base
#                                                image), reinstall host files, start
#   bash deck/scripts/rebuild.sh --update        git pull first
#   bash deck/scripts/rebuild.sh --reset-repo    the code itself is broken: stash
#                                                local changes (git stash list) and
#                                                reset to origin/main, then rebuild
#   bash deck/scripts/rebuild.sh --restore FILE  put back a data backup (made by
#                                                this script), then start
#   bash deck/scripts/rebuild.sh --list          list the data backups
#
# Data backups go to ~/runar-deck-backups (the newest 5 are kept). Run as the deck
# user, not with sudo: it asks for your password once.
set -euo pipefail

# Run from a copy: --update / --reset-repo rewrite this file, and bash reads a
# script as it goes.
if [ -z "${ODINEYE_REBUILD_REPO:-}" ]; then
  export ODINEYE_REBUILD_REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/../.." && pwd)"
  copy="$(mktemp --suffix=-odineye-rebuild.sh)"
  cp "${BASH_SOURCE[0]}" "$copy"
  exec bash "$copy" "$@"
fi
trap 'rm -f "${BASH_SOURCE[0]}"' EXIT

REPO="$ODINEYE_REBUILD_REPO"
DATA="$HOME/runar-deck"
BACKUPS="$HOME/runar-deck-backups"
TMP=/home/runar-containers/tmp
KEEP=5

ok()   { printf '  ok    %s\n' "$*"; }
fix()  { printf '  FIX   %s\n' "$*"; }
warn() { printf '  WARN  %s\n' "$*"; }
die()  { printf '  FAIL  %s\n' "$*"; exit 1; }
usage() { sed -n '2,17p' "$REPO/deck/scripts/rebuild.sh" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

UPDATE=0 RESET=0 RESTORE=""
while [ $# -gt 0 ]; do
  case $1 in
    --update) UPDATE=1 ;;
    --reset-repo) RESET=1 ;;
    --restore) RESTORE="${2:-}"; [ -n "$RESTORE" ] || die "--restore needs a backup file (see --list)"; shift ;;
    --list) ls -1t "$BACKUPS"/odineye-*.tar.gz 2>/dev/null || echo "no backups in $BACKUPS"; exit 0 ;;
    -h|--help) usage ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done

[ "$(id -u)" -ne 0 ] || die "run as the deck user, without sudo"
[ "$REPO" = "$DATA/src" ] || die "the repo must be at $DATA/src (it is at $REPO)"
cd "$REPO"
sudo -v || die "sudo needs your password (set one with: passwd)"
while sleep 50; do sudo -n true 2>/dev/null || exit; done & SUDO_KEEPALIVE=$!
trap 'kill $SUDO_KEEPALIVE 2>/dev/null; rm -f "${BASH_SOURCE[0]}"' EXIT

# Hand over to bringup.sh (exec skips the EXIT trap, so tidy up first).
start_up() {
  kill "$SUDO_KEEPALIVE" 2>/dev/null || true
  rm -f "${BASH_SOURCE[0]}"
  exec bash "$REPO/deck/scripts/bringup.sh"
}

stop_all() {
  echo "== stopping OdinEye"
  systemctl --user stop odineye-zap 2>/dev/null || true
  sudo systemctl stop pwnagotchi ragnar 2>/dev/null || true
  ok "ragnar, pwnagotchi and ZAP stopped"
}

backup() {
  echo "== backing up data"
  mkdir -p "$BACKUPS"; chmod 700 "$BACKUPS"
  local out="$BACKUPS/odineye-$(date +%Y%m%d-%H%M%S).tar.gz" items=()
  for p in ragnar pwnagotchi scope.json; do
    [ -e "$DATA/$p" ] && items+=("runar-deck/$p")
  done
  [ ${#items[@]} -gt 0 ] || { warn "no data to back up yet"; return; }
  # sudo: the containers write some of these files as root. Logs are left out:
  # they are big and nothing needs them back.
  sudo tar -czf "$out" -C "$HOME" --exclude='runar-deck/ragnar/data/logs' "${items[@]}"
  sudo chown "$(id -u):$(id -g)" "$out"; chmod 600 "$out"
  ok "$out ($(du -h "$out" | cut -f1))"
  ls -1t "$BACKUPS"/odineye-*.tar.gz | tail -n +$((KEEP + 1)) | xargs -r rm -f
}

if [ -n "$RESTORE" ]; then
  [ -f "$RESTORE" ] || die "no such backup: $RESTORE (see --list)"
  # Only ever extract our own three paths, never anything else in the archive.
  if tar -tzf "$RESTORE" | grep -vqE '^runar-deck/(ragnar|pwnagotchi|scope\.json)(/|$)'; then
    die "$RESTORE contains files outside runar-deck/{ragnar,pwnagotchi,scope.json}: not an OdinEye backup"
  fi
  stop_all
  backup   # the current state, in case the restore was a mistake
  echo "== restoring $RESTORE"
  stamp=$(date +%Y%m%d-%H%M%S)
  for p in ragnar pwnagotchi scope.json; do
    if tar -tzf "$RESTORE" | grep -qE "^runar-deck/$p(/|$)" && [ -e "$DATA/$p" ]; then
      sudo mv "$DATA/$p" "$DATA/$p.before-restore-$stamp"
    fi
  done
  sudo tar -xzf "$RESTORE" -C "$HOME"
  sudo chown "$(id -u):$(id -g)" "$DATA"/ragnar "$DATA"/ragnar/* "$DATA"/pwnagotchi 2>/dev/null || true
  ok "restored. The data it replaced is in $DATA/*.before-restore-$stamp (delete once happy)"
  start_up
fi

echo "== code ($REPO)"
git rev-parse -q --verify HEAD >/dev/null || die "git can't read the repo: re-clone it (README step 1) and run this again"
if [ "$RESET" -eq 1 ]; then
  if [ -n "$(git status --porcelain)" ]; then
    git stash push -u -m "rebuild.sh --reset-repo $(date +%F-%H%M)" >/dev/null
    fix "local changes stashed (get them back with: git stash pop)"
  fi
  git fetch -q origin
  git checkout -q main
  git reset -q --hard origin/main
  fix "reset to origin/main ($(git log -1 --format='%h %s'))"
elif [ "$UPDATE" -eq 1 ]; then
  git pull -q --ff-only || die "git pull failed: local changes in the way? try --reset-repo"
  ok "updated to $(git log -1 --format='%h %s')"
else
  ok "at $(git log -1 --format='%h %s')"
fi

echo "== preflight"
bash deck/scripts/preflight.sh | sed 's/^/  /' || die "preflight failed (see above)"

backup
stop_all

echo "== rebuilding images (no cache, fresh base image: this takes a while)"
# Built before anything is removed: if a build fails (no internet, say) the old
# image keeps its tag and OdinEye still starts as it was.
sudo env TMPDIR="$TMP" podman build --no-cache --pull=always -t localhost/ragnar:deck -f Dockerfile . \
  || die "ragnar build failed: the old image is untouched. Run bringup.sh to start it as it was"
ok "ragnar image built"
sudo env TMPDIR="$TMP" podman build --no-cache --pull=always -t localhost/pwnagotchi:deck deck/pwnagotchi \
  || die "pwnagotchi build failed: the old image is untouched. Run bringup.sh to start it as it was"
ok "pwnagotchi image built"
sudo podman rm -f -i ragnar pwnagotchi >/dev/null
sudo podman image prune -f >/dev/null
ok "old images removed"

echo "== reinstalling host files"
for q in ragnar pwnagotchi; do
  sudo install -D -m 0644 "deck/quadlets/$q.container" "/etc/containers/systemd/$q.container"
done
sudo install -D -m 0644 deck/host/99-runar-pwnagotchi.rules /etc/udev/rules.d/99-runar-pwnagotchi.rules
sudo udevadm control --reload
sudo systemctl daemon-reload
ok "quadlets and udev rule"
deck/ui/install-ui.sh
ok "Game Mode UI"

echo "== starting"
start_up
