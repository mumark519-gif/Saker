# Common tasks for the Saker monorepo. Run `make help` for the list.
.PHONY: help install test test-work test-code lint build deploy-check

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

install: ## Install dependencies for both products
	cd work && pip install -r requirements.txt
	cd work/frontend && npm ci
	cd code && pip install -r apps/api/requirements.txt
	cd code/apps/web && npm ci

test: test-work test-code ## Run every test suite

test-work: ## Saker Work backend and frontend tests
	cd work && python -m pytest tests --ignore=tests/e2e -q
	cd work/frontend && npm test && npm run build

test-code: ## Saker Code API and web tests
	cd code && PYTHONPATH=apps/api python -m pytest tests -q
	cd code/apps/web && npx vitest run && npm run build

lint: ## Lint Saker Work's backend
	cd work && python -m ruff check --select F,I app scripts tests

build: ## Build production images
	docker compose -f deploy/docker-compose.yml --env-file deploy/.env build

deploy-check: ## Validate the production stack configuration
	POSTGRES_PASSWORD=check WORK_SECRET_KEY=check CODE_SECRET_KEY=check SAKER_INTERNAL_TOKEN=check docker compose -f deploy/docker-compose.yml --env-file deploy/.env.example config --quiet
