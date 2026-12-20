# Makefile — Aria development shortcuts
# Usage: make test | make test-quick | make test-integration | make build | make up

# The compose file of the stack; Compose reads stacks/brain/.env beside it.
STACK_FILE = stacks/brain/docker-compose.yml
COMPOSE = docker compose -f $(STACK_FILE)
API_CONTAINER = aria-api

# ============================================================================
# Testing
# ============================================================================

.PHONY: test test-quick test-integration test-arch inventory-check litellm-config-check

# Explicit paths only: the rest of tests/ sends requests to the API it finds on localhost.
HOST_SUITE = tests/unit tests/skills tests/test_streaming_activity.py tests/test_chat_activity_dom.py tests/test_backup_delivery.py

test: ## Run the host suite (explicit paths, no container)
	python -m pytest $(HOST_SUITE) -v --tb=short

test-quick: ## Run unit + arch tests only (no network)
	pytest tests/test_architecture.py tests/test_imports.py -v --tb=short

test-integration: ## Run live integration tests against the instance named in ARIA_TEST_API_URL
	python -m pytest tests/integration -v --tb=short -m integration

test-arch: ## Run architecture compliance tests
	pytest tests/test_architecture.py -v --tb=short

inventory-check: ## Verify the third-party inventory and modular notices
	python3 scripts/component_inventory.py --check

litellm-config-check: ## Verify LiteLLM routes match the model catalog
	python3 scripts/generate_litellm_config.py --check

test-coverage: ## Run the host suite with coverage report
	python -m pytest $(HOST_SUITE) --cov=src/api --cov-report=term-missing

# ============================================================================
# Docker
# ============================================================================

.PHONY: build up up-local down ps logs restart check-env

build: ## Build all containers
	$(COMPOSE) build

check-env: ## Bootstrap stacks/brain/.env from .env.example if absent (safe no-op when .env exists)
	@bash scripts/first-run.sh --auto

up: check-env ## First start of all services (auto-bootstraps .env; refused while the stack runs)
	@if [ -n "$$($(COMPOSE) ps -q 2>/dev/null)" ]; then \
		echo "The stack is running. Change it service by service: docs/operations/deploy.md. To start over: make down, then make up."; exit 1; fi
	$(COMPOSE) up -d

up-local: check-env ## Start the Docker-native Ollama fallback profile
	@port=$$(sed -n 's/^OLLAMA_CONTAINER_PORT=//p' stacks/brain/.env | tail -n 1); \
	port=$${port:-11434}; \
	OLLAMA_URL="http://aria-ollama:$${port}" OLLAMA_API_BASE="http://aria-ollama:$${port}" \
		$(COMPOSE) --profile local-models up -d aria-ollama aria-ollama-models litellm

down: ## Stop all services
	$(COMPOSE) down

ps: ## List the services and their state
	$(COMPOSE) ps

logs: ## Tail logs
	$(COMPOSE) logs -f --tail=50

restart: ## Restart API container
	$(COMPOSE) restart $(API_CONTAINER)

# ============================================================================
# Set-up checks
# ============================================================================

.PHONY: doctor env-init

doctor: ## Check stacks/brain/.env against .env.example and the compose file (names and verdicts, never a value)
	@python3 scripts/aria_doctor.py check

env-init: ## Write a new stacks/brain/.env with generated secrets (refuses to overwrite an existing file)
	@python3 scripts/aria_doctor.py init

# ============================================================================
# Development
# ============================================================================

.PHONY: lint format check verify-deploy watchdog hooks security-scan audit-deps guardrail

lint: security-scan ## Run linting + security scans
	ruff check aria_skills/ aria_agents/ aria_models/ src/
	@echo "Lint and security scans complete"

security-scan: ## Run SAST security scan (bandit)
	bandit -r aria_skills/ aria_engine/ src/ -c pyproject.toml -f json -o bandit-report.json || true
	@echo "Bandit scan complete. See bandit-report.json"

audit-deps: ## Run dependency vulnerability scan (pip-audit)
	pip-audit --format json --output pip-audit-report.json || true
	@echo "Dependency audit complete. See pip-audit-report.json"

format: ## Auto-format code
	ruff format aria_skills/ aria_agents/ aria_models/ src/

check: lint test-quick inventory-check litellm-config-check ## Lint + quick/generated-file checks

verify-deploy: ## Run deployment verification script
	./tests/e2e/verify_deployment.sh --quick

guardrail: ## Fail-fast check for Mac/Web->Docker API path auth & CSRF regressions
	python tests/integration/guardrail_web_api_path.py

watchdog: ## Run one health watchdog cycle for aria-api
	./scripts/health_watchdog.sh aria-api

hooks: ## Install git pre-commit hook
	./scripts/install_hooks.sh

# ============================================================================
# Help
# ============================================================================

.DEFAULT_GOAL := help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'
