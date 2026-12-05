#!/usr/bin/env bash
# OdinEye entrypoint for the Ragnar container.
# Writes the Deck's fixed settings (deck/config/enforced.json) over Ragnar's
# config on every start, then hands off to the upstream entrypoint unchanged.
# Ragnar's web UI can still change other settings; these ones come back on restart.
set -euo pipefail

ENFORCED=/opt/deck/config/enforced.json
CONFIG=/opt/ragnar/config/shared_config.json

mkdir -p "$(dirname "$CONFIG")"
python3 - "$ENFORCED" "$CONFIG" <<'PY'
import json, os, sys
enforced_path, config_path = sys.argv[1], sys.argv[2]
with open(enforced_path) as f:
    enforced = {k: v for k, v in json.load(f).items() if not k.startswith('_')}
config = {}
if os.path.exists(config_path) and os.path.getsize(config_path):
    try:
        with open(config_path) as f:
            config = json.load(f)
    except json.JSONDecodeError:
        print(f"[deck] {config_path} is not valid JSON, starting from defaults", file=sys.stderr)
config.update(enforced)
tmp = config_path + '.tmp'
with open(tmp, 'w') as f:
    json.dump(config, f, indent=4)
os.replace(tmp, config_path)
print(f"[deck] enforced {len(enforced)} settings: {', '.join(sorted(enforced))}")
PY

# No NetworkManager in here (and no access to the Deck's): a stub nmcli that
# reports it down, so Ragnar falls back to read-only `iw`. /usr/local/bin is on
# sudo's secure_path too, which Ragnar's many `sudo nmcli` calls go through.
command -v nmcli >/dev/null || install -m 755 /opt/deck/bin/nm-stub/nmcli /usr/local/bin/nmcli

# ZAP runs on the Deck as a Flatpak (deck/zap/odineye-zap.service), outside this
# container; Ragnar drives it over 127.0.0.1 (host network). bringup.sh writes
# the address and API key into the mounted config dir.
ZAP_ENV=/opt/ragnar/config/zap_remote.env
if [ -r "$ZAP_ENV" ]; then
    set -a; . "$ZAP_ENV"; set +a
    echo "[deck] ZAP: using the Deck's ZAP daemon at ${RAGNAR_ZAP_REMOTE_URL:-?}"
fi

# Deck theme for the dashboard (container copy only). Cosmetic: never block startup.
python3 /opt/deck/bin/ragnar-theme.py /opt/ragnar/web /opt/deck/ui/runar_ui/art/out/icon.png \
    || echo "[deck] theme not applied, starting with Ragnar's own look" >&2

exec /opt/ragnar/docker/entrypoint.sh "$@"
