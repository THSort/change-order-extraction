.DEFAULT_GOAL := help
.PHONY: help setup extract samples schema test check eval

PYTHON := .venv/bin/python
SAMPLES := $(wildcard samples/*.pdf)

# Passed through the environment, so a file name can never run as a shell command.
export INPUT_PATH := $(value FILE)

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

samples: $(SAMPLES:samples/%.pdf=outputs/%.json) ## Extract every PDF in samples/ (use -j6; delete outputs/ to redo)

outputs/%.json: samples/%.pdf .venv/ready
	@mkdir -p outputs/review
	@$(PYTHON) -m change_order $< > $@.tmp 2> outputs/review/$*.txt || { cat outputs/review/$*.txt >&2; rm -f $@.tmp outputs/review/$*.txt; exit 1; }
	@mv $@.tmp $@ && echo "$@"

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
