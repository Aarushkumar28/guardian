#!/bin/sh
# Build a cache from finalized public candles when starting a fresh demo host.
set -eu
umask 077
market=${GUARDIAN_MARKET_DB_PATH:-data/market.db}
marker="${market}.guardian-demo-ready"
if [ -f "$market" ] && [ -f "$marker" ]; then exit 0; fi
.venv/bin/python scripts/ingest_history.py --incremental \
  --start "${GUARDIAN_DEMO_FROM:-2026-06-14T00:00:00Z}" \
  --end "${GUARDIAN_DEMO_THROUGH:-2026-12-11T00:00:00Z}"
.venv/bin/python scripts/seed_marketplace.py --days 180
touch "$marker"
