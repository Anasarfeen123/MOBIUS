# MOBIUS developer commands. Run `make help`.
SHELL := /bin/bash
COMPOSE ?= docker compose
PSQL = $(COMPOSE) exec -T postgres psql -v ON_ERROR_STOP=1 -U $${POSTGRES_USER:-mobius} -d $${POSTGRES_DB:-mobius}

.DEFAULT_GOAL := help
.PHONY: help up down logs migrate migrate-after seed db-reset db-audit fixture-exporter api-dev web-dev web-mock web-check e2e test test-api test-web load-records \
        validate lint fmt openapi demo images-save clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

up: ## Start postgres, api and web
	$(COMPOSE) up -d --build

down: ## Stop the stack
	$(COMPOSE) down

logs: ## Follow logs
	$(COMPOSE) logs -f

# 0034 references a cluster role; provision it before executing the immutable SQL.
define apply_migration
if [[ "$$f" == db/migrations/0034_* ]]; then $(PSQL) -q -f /db/security/bootstrap_evidence_reader.sql || exit 1; fi; \
  echo "→ $$f"; $(PSQL) -q -f /$$f || exit 1
endef

migrate: ## Apply db/migrations in order
	@for f in db/migrations/*.sql; do $(apply_migration); done

migrate-after: ## Upgrade from a confirmed migration number (AFTER=0014); never guess the number
	@[[ "$(AFTER)" =~ ^[0-9]{4}$ ]] || { echo 'Set AFTER to the last confirmed applied migration (four digits).' >&2; exit 2; }
	@compgen -G "db/migrations/$(AFTER)_*.sql" >/dev/null || { echo 'Unknown migration number.' >&2; exit 2; }
	@for f in db/migrations/*.sql; do base=$$(basename "$$f"); if [[ "$${base:0:4}" > "$(AFTER)" ]]; then $(apply_migration); fi; done

db-audit: ## Read-only counts and blocker totals for all dataset versions (migrations through 0031)
	$(PSQL) -f /db/audit_database.sql

seed: ## Load reference seeds (taxonomy)
	@for f in db/seeds/*.sql; do echo "→ $$f"; $(PSQL) -q -f /$$f || exit 1; done

db-reset: ## DESTRUCTIVE: drop BOTH schemas and rebuild (CONFIRM_RESET=1; backup first)
	@test "$(CONFIRM_RESET)" = "1" || { echo 'Refusing reset. Back up both schemas and explicitly set CONFIRM_RESET=1.' >&2; exit 2; }
	$(PSQL) -c "BEGIN; DROP SCHEMA IF EXISTS mobius_private CASCADE; DROP SCHEMA IF EXISTS mobius CASCADE; COMMIT;"
	$(MAKE) migrate seed

fixture-exporter: ## Load the exporter test fixture (synthetic, not seed data; run after db-reset)
	@echo "→ db/fixtures/exporter_sample.sql"; $(PSQL) -q -f /db/fixtures/exporter_sample.sql

api-dev: ## Run the API locally with reload
	cd api && uv run uvicorn app.main:app --reload --port 8000

web-dev: ## Run the web app locally (LIVE if the API is up, else CACHED)
	cd web && npm run dev

web-mock: ## Run the web app with ILLUSTRATIVE data (no API needed) on :5173
	cd web && npm run dev:mock

web-check: ## Lint, typecheck, unit tests and build for the web app
	cd web && npm run lint && npm run typecheck && npm test && npm run build

e2e: ## End-to-end browser tests (set CHROMIUM_PATH to use a system Chromium)
	cd web && npm run e2e

test: test-api test-web ## Run all tests

test-api:
	cd api && uv run pytest

test-web:
	cd web && npm test

load-records: ## Load data/records/*.yaml into a draft dataset version (VERSION=seed-v0.1)
	cd api && uv run python -m app.provenance.loader --version $${VERSION:-seed-v0.1} \
		--database-url $${MOBIUS_DATABASE_URL:-postgresql://mobius:mobius@localhost:5432/mobius}

validate: ## Run the V1–V18 acceptance suite and print status
	@test -n "$$MOBIUS_TEST_DATABASE_URL" || { echo "Set a dedicated MOBIUS_TEST_DATABASE_URL first." >&2; exit 2; }
	cd api && uv run pytest tests/validation -q -rs

lint: ## Lint and type-check everything
	cd api && uv run ruff check . && uv run ruff format --check . && uv run mypy app
	cd web && npm run lint && npm run typecheck

fmt: ## Auto-format
	cd api && uv run ruff format . && uv run ruff check --fix .

openapi: ## Export the OpenAPI schema for the web client
	cd api && uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=2))" > ../web/src/api/openapi.json

demo: ## Offline finale demo (see docs/runbook-demo.md)
	./scripts/demo.sh

images-save: ## Save built images for offline use
	mkdir -p dist && docker save $$($(COMPOSE) config --images) -o dist/images.tar

clean: ## Remove build artefacts
	rm -rf web/dist api/.pytest_cache api/.mypy_cache api/.ruff_cache dist
