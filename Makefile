# ============================================================================
# DataForge — Makefile
#
# Targets:
#   make install     — editable install with dev deps
#   make test        — pytest with coverage
#   make lint        — ruff check
#   make format      — ruff auto-format
#   make typecheck   — mypy
#   make ci          — lint + typecheck + test
#   make analyze     — analyze sample.csv
#   make run         — run pipeline on sample.csv (auto mode)
#   make docker-build — build Docker image
#   make docker-run  — run pipeline in Docker
#   make web         — launch Streamlit web UI
#   make web-install — install web UI dependencies
#   make clean       — remove caches/build artifacts
# ============================================================================

.PHONY: install test lint format typecheck ci analyze run web web-install docker-build docker-run docker-compose-dev clean help

PYTHON := python
PYTEST := $(PYTHON) -m pytest

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

install: ## Editable install with dev dependencies
	$(PYTHON) -m pip install -e ".[dev]"

test: ## Run test suite with coverage
	$(PYTEST) tests/ -v --cov=pipeline --cov-report=term-missing

lint: ## Lint with ruff
	ruff check src/ tests/

format: ## Auto-format with ruff
	ruff format src/ tests/
	ruff check --fix src/ tests/

typecheck: ## Static type checking with mypy
	mypy src/pipeline/core/ src/pipeline/domain/

ci: lint typecheck test ## Run full CI locally (lint + typecheck + test)

analyze: ## Analyze the sample CSV
	$(PYTHON) -m pipeline.cli analyze data/raw/sample.csv

run: ## Run the full pipeline on sample.csv (auto mode)
	$(PYTHON) -m pipeline.cli run data/raw/sample.csv --auto

web-install: ## Install web UI dependencies (streamlit)
	$(PYTHON) -m pip install -e ".[web]"

web: ## Launch the Streamlit web UI
	$(PYTHON) -m streamlit run web/app.py

docker-build: ## Build the Docker image
	docker build -t dataforge:1.0.0 .

docker-run: ## Run the pipeline inside Docker (auto mode)
	docker run --rm \
		-v $(PWD)/data:/app/data \
		-v $(PWD)/exports:/app/exports \
		-v $(PWD)/state:/app/state \
		dataforge:1.0.0 run data/raw/sample.csv --auto

docker-compose-dev: ## Start Jupyter dev environment via docker compose
	docker compose --profile dev up jupyter

clean: ## Remove caches and build artifacts
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .mypy_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	rm -rf .coverage coverage.xml dist build