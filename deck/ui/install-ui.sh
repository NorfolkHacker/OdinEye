#!/usr/bin/env bash
# Install / remove the OdinEye Game Mode UI for the 'deck' user (SteamOS).
#   deck/ui/install-ui.sh              install or update (idempotent)
#   deck/ui/install-ui.sh --art        (re)copy Steam library art only
#   deck/ui/install-ui.sh --uninstall  remove everything this script added
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
VENV="${RUNAR_VENV:-$HOME/runar-deck/ui-venv}"
APPS="$HOME/.local/share/applications"
DESKTOP="$APPS/runar-deck.desktop"
ICON="$HOME/.local/share/icons/runar-deck.png"
POLKIT_SRC="$REPO/deck/host/50-runar-deck.rules"
POLKIT=/etc/polkit-1/rules.d/50-runar-deck.rules
STEAM_ROOT="${STEAM_ROOT:-$HOME/.local/share/Steam}"
# Written right after steamos-add-to-steam succeeds: Steam flushes shortcuts.vdf
# late, so the vdf grep alone can miss the shortcut and add a duplicate on re-run.
MARKER="$HOME/.local/share/runar-deck/added-to-steam"
NAME=OdinEye
# The shortcut's name before the rename. An existing shortcut keeps working
# under it until you rename it in Steam (Properties), so no duplicate is added.
OLD_NAME=Runar-Deck

art() {
  if "$VENV/bin/python" -m runar_ui.steamart --steam-root "$STEAM_ROOT" --name "$NAME"; then
    echo "Steam art installed. Restart Steam to see it."
  elif "$VENV/bin/python" -m runar_ui.steamart --steam-root "$STEAM_ROOT" --name "$OLD_NAME"; then
    echo "Steam art installed on your '$OLD_NAME' shortcut. In Steam, open its Properties and rename it to '$NAME'."
  else
    echo "Steam art: $NAME isn't in Steam's shortcuts yet. Restart Steam, then run: $0 --art"
  fi
}

uninstall() {
  if [ -e "$VENV/bin/python" ]; then
    for n in "$NAME" "$OLD_NAME"; do
      "$VENV/bin/python" -m runar_ui.steamart --remove --steam-root "$STEAM_ROOT" --name "$n" || true
    done
  fi
  rm -f "$DESKTOP" "$ICON" "$MARKER"
  if [ -e "$VENV/pyvenv.cfg" ]; then
    rm -rf "$VENV"
  else
    echo "warning: $VENV is not a venv (no pyvenv.cfg); not removing it." >&2
  fi
  if [ -e "$POLKIT" ] || sudo test -e "$POLKIT"; then
    sudo rm -f "$POLKIT"
  fi
  echo "Removed. Steam keeps its own shortcut list: remove '$NAME' from the library by hand."
}

install() {
  if [ ! -x "$VENV/bin/python" ]; then
    python3 -m venv "$VENV"
  fi
  "$VENV/bin/pip" install -q --upgrade pip
  "$VENV/bin/pip" install -e "$HERE"

  mkdir -p "$APPS" "$(dirname "$ICON")"
  cp "$HERE/runar_ui/art/out/icon.png" "$ICON"
  sed -e "s#@VENV@#$VENV#g" -e "s#@ICON@#$ICON#g" "$HERE/runar-deck.desktop.in" > "$DESKTOP"
  chmod +x "$DESKTOP"

  if ! sudo cmp -s "$POLKIT_SRC" "$POLKIT" 2>/dev/null; then
    echo "Installing polkit rule (needs sudo): lets 'deck' start/stop/restart pwnagotchi.service only"
    sudo install -D -m 0644 "$POLKIT_SRC" "$POLKIT"
  fi

  if command -v steamos-add-to-steam >/dev/null 2>&1; then
    if ! grep -qa -e "$NAME" -e "$OLD_NAME" "$STEAM_ROOT"/userdata/*/config/shortcuts.vdf 2>/dev/null && [ ! -e "$MARKER" ]; then
      if steamos-add-to-steam "$DESKTOP"; then
        mkdir -p "$(dirname "$MARKER")"
        touch "$MARKER"
        sleep 5
      else
        echo "steamos-add-to-steam failed (is Steam running?). Add $DESKTOP to Steam by hand, then run: $0 --art"
      fi
    fi
    art
  else
    echo "steamos-add-to-steam not found (not SteamOS?): add $DESKTOP to Steam by hand."
  fi
  echo "Done. Launch '$NAME' from your Steam library (Game Mode)."
}

case "${1:-}" in
  "") install ;;
  --art) art ;;
  --uninstall) uninstall ;;
  *) echo "usage: $0 [--art|--uninstall]"; exit 2 ;;
esac
