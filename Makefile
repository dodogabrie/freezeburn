.PHONY: help install lint format typecheck test test-unit test-integration check clean

help:           ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

install:        ## Install dev dependencies
	pip install -e ".[dev]"
	pre-commit install

lint:           ## Run ruff linter
	ruff check freezeburn/ tests/

format:         ## Format code with ruff
	ruff format freezeburn/ tests/
	ruff check --fix freezeburn/ tests/

typecheck:      ## Run mypy
	mypy freezeburn/

test:           ## Run all tests
	pytest

test-unit:      ## Run unit tests only
	pytest tests/test_core.py -v

test-integration: ## Run integration tests only
	pytest tests/test_integration.py -v

check:          ## Run all checks (lint + typecheck + test)
	$(MAKE) lint
	$(MAKE) typecheck
	$(MAKE) test

clean:          ## Remove build artifacts
	rm -rf build/ dist/ *.egg-info/ .mypy_cache/ .pytest_cache/ .ruff_cache/
	find . -type d -name __pycache__ -exec rm -rf {} +
