# browser-automation: Playwright helper for attaching to a running Chromium over CDP.
#
#   make                              show this help
#   make install                      install Python deps
#   make test                         syntax + import smoke test
#   make launch-chromium              launch Chromium with remote debugging
#   make run-chromium ARGS="--list"   attach to a running Chromium over CDP
#   make run-czj ARGS="--cdp ..."     navigate the Ningbo finance portal to 电子缴款书（直接解缴）
#   make run-czj ARGS="--search-name NAME"  find a payer name in the 已开票 list
#
# Chromium is NOT downloaded here: this tool attaches to an already-running
# browser. All generated files live outside the chezmoi source tree: VENV, TMPDIR.

PYTHON ?= python3
UV ?= uv
VENV ?= $(HOME)/.local/share/browser-automation/venv
TMPDIR ?= $(HOME)/.local/share/browser-automation/tmp
PIP_CACHE_DIR ?= $(TMPDIR)/pip-cache
PY := $(VENV)/bin/python
ARGS ?=
CHROMIUM ?= $(firstword $(foreach c,chromium chromium-browser google-chrome google-chrome-stable,$(shell command -v $(c) 2>/dev/null)))
CDP_PORT ?= 9222
CHROMIUM_PROFILE ?= $(TMPDIR)/chromium-debug

# chezmoi strips the executable_ prefix on apply; support both source and target dirs.
CHROMIUM_PY := $(firstword $(wildcard chromium_cdp_connect.py) executable_chromium_cdp_connect.py)
CZJ_PY := $(firstword $(wildcard czj_navigate.py) executable_czj_navigate.py)

export TMPDIR
export PIP_CACHE_DIR

.DEFAULT_GOAL := help

.PHONY: help install install-python test launch-chromium run-chromium run-czj

help:
	@echo "browser-automation"
	@echo "  make install                 install Python deps"
	@echo "  make test                    syntax + import smoke test"
	@echo "  make launch-chromium         launch Chromium with remote debugging"
	@echo "  make run-chromium ARGS='...' attach to a running Chromium over CDP"
	@echo "  make run-czj ARGS='...'     navigate and fill the 电子缴款书 form"
	@echo "  make run-czj ARGS='--search-name NAME'  search the 已开票 list by payer name"
	@echo ""
	@echo "VENV      = $(VENV)"
	@echo "CHROMIUM  = $(CHROMIUM)"
	@echo "CDP_PORT  = $(CDP_PORT)"

install: install-python

install-python:
	@mkdir -p $(TMPDIR) $(PIP_CACHE_DIR)
	@if [ ! -x $(PY) ]; then \
		if command -v $(UV) >/dev/null 2>&1; then \
			$(UV) venv $(VENV) --python $(PYTHON); \
		else \
			$(PYTHON) -m venv $(VENV); \
		fi; \
	fi
	@if command -v $(UV) >/dev/null 2>&1; then \
		$(UV) pip install --python $(PY) -r requirements.txt; \
	else \
		$(PY) -m pip install --upgrade pip && $(PY) -m pip install -r requirements.txt; \
	fi

test:
	@test -x $(PY) || { echo "Run 'make install' first"; exit 1; }
	$(PY) -m py_compile $(CHROMIUM_PY) $(CZJ_PY)
	$(PY) -c "import playwright; print('playwright import ok')"

launch-chromium:
	@if [ -z "$(CHROMIUM)" ]; then echo "Chromium not found; set CHROMIUM=/path/to/chromium"; exit 1; fi
	@mkdir -p $(CHROMIUM_PROFILE)
	$(CHROMIUM) --remote-debugging-port=$(CDP_PORT) --remote-allow-origins='*' --user-data-dir=$(CHROMIUM_PROFILE) --no-first-run

run-chromium:
	$(PY) $(CHROMIUM_PY) $(ARGS)

run-czj:
	$(PY) $(CZJ_PY) $(ARGS)
