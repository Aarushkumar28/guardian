SHELL := /bin/bash
UV ?= uv
API := apps/api
WEB := apps/web
COMPOSE := docker compose -f infra/docker-compose.yml

.PHONY: setup check check-py check-web dev api web replay seed demo down

setup:
	$(UV) sync --all-packages
	@if [ -f $(WEB)/package.json ]; then cd $(WEB) && npm install; fi

check: check-py check-web

check-py:
	$(UV) run ruff check .
	$(UV) run ruff format --check .
	@if [ -d packages/risk/guardian_risk ]; then \
		$(UV) run mypy packages/risk/guardian_risk packages/sim/guardian_sim packages/delta/guardian_delta apps/api/guardian_api; \
	fi
	@if [ -d scripts ]; then $(UV) run mypy scripts; fi
	$(UV) run pytest

check-web:
	@if [ -f $(WEB)/package.json ]; then \
		cd $(WEB) && npm run lint && npm run typecheck && npm run build; \
	fi

dev:
	@echo "Run 'make api' and 'make web' in separate shells."

api:
	$(UV) run uvicorn guardian_api.main:app --reload --port 8000

web:
	cd $(WEB) && npm run dev

replay:
	$(UV) run python scripts/run_replay.py

seed:
	$(UV) run python scripts/run_replay.py --seed 42 --json /tmp/guardian-replay-seed42.json

demo:
	$(COMPOSE) up --build

down:
	$(COMPOSE) down --remove-orphans
