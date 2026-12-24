.DEFAULT_GOAL := help
.PHONY: help setup extract samples schema test check eval

PYTHON := .venv/bin/python

# Passed through the environment, so a file name can never run as a shell command.
# Make would also export FILE itself, after expanding any $(...) inside it.
export INPUT_PATH := $(value FILE)
unexport FILE

help: ## Show the commands
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-9s %s\n", $$1, $$2}'

setup: .venv/ready ## Install into .venv (also runs on first use)

.venv/ready: requirements.txt pyproject.toml
	@python3 -m venv .venv >&2
	@$(PYTHON) -m pip install --quiet --disable-pip-version-check -r requirements.txt >&2
	@$(PYTHON) -m pip install --quiet --disable-pip-version-check --no-deps -e . >&2
	@touch $@

extract: .venv/ready ## FILE=<path>  Print the JSON for one change order
	@$(PYTHON) -m change_order "$$INPUT_PATH"

samples: .venv/ready ## Extract every PDF in samples/ into outputs/
	@mkdir -p outputs/review
	@find samples -maxdepth 1 -iname '*.pdf' -print0 | xargs -0 -n 1 -P 6 sh scripts/extract_sample.sh

schema: .venv/ready ## Regenerate the published JSON Schema
	@$(PYTHON) -m change_order --schema > schema/change_order.schema.json

test: .venv/ready ## Run the tests (no key or network needed)
	@$(PYTHON) -m pytest -q

check: .venv/ready ## Format, lint, type-check and test
	@$(PYTHON) -m ruff format --check .
	@$(PYTHON) -m ruff check .
	@$(PYTHON) -m mypy
	@$(PYTHON) -m pytest -q

eval: .venv/ready ## Score the pipeline against labelled documents (needs a key)
	@$(PYTHON) eval/run_eval.py
