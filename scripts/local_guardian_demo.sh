#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -f data/market.db ]; then sh scripts/bootstrap_recorded_demo.sh; fi
(cd apps/web && npm run build)
export GUARDIAN_MODE=replay ENFORCEMENT=suggest GUARDIAN_LIVE_PAPER_ENABLED=false
export GUARDIAN_DB_PATH=${GUARDIAN_DB_PATH:-data/guardian-review.db}
export GUARDIAN_HISTORICAL_PAPER_DB_PATH=${GUARDIAN_HISTORICAL_PAPER_DB_PATH:-data/guardian-review-paper.db}
exec .venv/bin/uvicorn guardian_api.web_runtime:local_app --host 127.0.0.1 --port "${PORT:-5202}"
