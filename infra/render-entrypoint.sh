#!/bin/sh
set -eu
umask 077

# Render secret files are text. Accept compressed recordings as base64 plus the event JSON.
# Decode only within the authorized prototype and keep the archive out of the build context.
if [ "${GUARDIAN_DELTA_DISTRIBUTION_AUTHORIZED:-false}" = true ] &&
   [ -z "${GUARDIAN_RECORDINGS_DIR:-}" ] &&
   [ -s /etc/secrets/delta-5m.json.gz.b64 ] &&
   [ -s /etc/secrets/delta-event-days.json ]; then
    guardian_data=$(mktemp -d)
    base64 -d /etc/secrets/delta-5m.json.gz.b64 > "$guardian_data/delta-5m.json.gz"
    cp /etc/secrets/delta-event-days.json "$guardian_data/delta-event-days.json"
    gzip -t "$guardian_data/delta-5m.json.gz"
    export GUARDIAN_RECORDINGS_DIR="$guardian_data"
fi

exec .venv/bin/uvicorn guardian_api.web_runtime:app --host 0.0.0.0 --port "${PORT:-10000}"
