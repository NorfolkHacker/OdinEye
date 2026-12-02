#!/usr/bin/env bash
# Runar-Deck preflight: check the host (SteamOS / Arch) has what the install needs.
# Installs nothing and changes nothing. Usage: bash deck/scripts/preflight.sh
# Everything Debian-specific (apt-get) happens inside the containers, never here.
set -u
fail=0
ok()   { echo "  ok    $*"; }
bad()  { echo "  FAIL  $*"; fail=1; }
warn() { echo "  warn  $*"; }

echo "== host"
. /etc/os-release 2>/dev/null && ok "${PRETTY_NAME:-unknown} (${ID:-?})"
command -v apt-get >/dev/null && warn "apt-get exists: not SteamOS? (fine, just unexpected)"

echo "== tools"
for t in git podman iw sudo systemctl udevadm python3; do
  command -v "$t" >/dev/null && ok "$t" || bad "$t not found"
done

echo "== podman"
if command -v podman >/dev/null; then
  ok "$(podman --version)"
  gen=""
  for g in /usr/lib/systemd/system-generators/podman-system-generator /usr/libexec/podman/quadlet /usr/lib/podman/quadlet; do
    [ -e "$g" ] && gen="$g" && break
  done
  [ -n "$gen" ] && ok "quadlet ($gen)" || bad "quadlet generator not found (needs podman 4.4+)"
  # Rootful storage: on SteamOS /var is tiny, so images must live on /home.
  gr=$(sed -n 's/^graphroot *= *"\(.*\)"/\1/p' /etc/containers/storage.conf 2>/dev/null | head -1)
  gr=${gr:-/var/lib/containers/storage}
  d=$gr; while [ ! -d "$d" ]; do d=$(dirname "$d"); done
  free=$(df -Pk "$d" | awk 'NR==2{print int($4/1048576)}')
  if [ "$free" -ge 10 ]; then ok "image storage $gr (${free}G free)"
  else bad "image storage $gr has ${free}G free (need ~10G): run sudo bash deck/scripts/podman-storage.sh"; fi
fi

echo "== python"
if command -v python3 >/dev/null; then
  v=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' && ok "python $v" || bad "python $v (need 3.11+)"
  tmp=$(mktemp -d)
  if python3 -m venv "$tmp/v" >/dev/null 2>&1 && [ -x "$tmp/v/bin/pip" ]; then ok "venv + pip"; else bad "python3 -m venv failed (UI install needs it)"; fi
  rm -rf "$tmp"
fi

echo "== paths"
[ "$(id -un)" = deck ] && ok "user deck" || warn "user is $(id -un); quadlets expect /home/deck"
[ -d "$HOME/runar-deck/src/deck" ] && ok "~/runar-deck/src" || bad "repo not at ~/runar-deck/src (quadlets need that path)"
[ -d /etc/polkit-1/rules.d ] && ok "/etc/polkit-1/rules.d" || warn "/etc/polkit-1/rules.d missing (install-ui.sh creates it)"

echo
[ $fail -eq 0 ] && echo "Preflight passed." || echo "Preflight found problems (FAIL lines above). Paste this to Claude."
exit $fail
