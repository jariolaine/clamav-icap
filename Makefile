SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

ACTIONLINT ?= actionlint
PLATFORM ?=
export PLATFORM DEV_SOURCE DEV_REVISION

.PHONY: help lint-workflows lint-shell-syntax lint-shellcheck lint-shell lint \
	test-unit test-apex test-compose test check-context check build smoke integration scan ci

help:
	@printf '%s\n' \
	  'ClamAV ICAP development commands (run from the repository root)' \
	  '  make lint          Workflow lint, shell syntax and ShellCheck' \
	  '  make test          Offline Python/APEX tests and Compose model checks' \
	  '  make check         Lint, tests and runtime-only build-context check' \
	  '  make build         Fresh native development image (clamav-icap:dev-ci)' \
	  '  make smoke         Fresh disposable scanner; clean/EICAR smoke probe' \
	  '  make integration   Fresh disposable scanner; full ICAP and operations tests' \
	  '  make scan          Fresh native image; pinned Trivy and security reports' \
	  '  make ci            Local PR-tier equivalent: check and native build' \
	  '  PLATFORM=linux/amd64 or linux/arm64 (defaults to native Linux)' \
	  '  ACTIONLINT=/path/to/actionlint optionally selects the linter'

lint-workflows:
	@command -v "$(ACTIONLINT)" >/dev/null || { echo 'actionlint not found; see docs/testing.md or set ACTIONLINT=/path/to/actionlint' >&2; exit 127; }
	"$(ACTIONLINT)" -color

lint-shell-syntax:
	@for script in scripts/*.sh tests/*.sh; do bash -n "$$script" || exit 1; done

lint-shellcheck:
	shellcheck -x scripts/*.sh tests/*.sh

lint-shell: lint-shell-syntax lint-shellcheck

lint: lint-workflows lint-shell

test-unit:
	python3 -B -m unittest discover -s tests -p test_unit.py -v
	python3 -B -m unittest discover -s tests -p 'test_release*.py' -v
	python3 -B -m unittest discover -s tests -p test_security.py -v
	python3 -B -m unittest discover -s tests -p test_repository.py -v
	python3 -B -m unittest discover -s tests -p test_development.py -v

test-apex:
	node --test apex/plugin/tests/*.test.cjs apex/test-app/tests/diagnostics.test.js

test-compose:
	python3 -B tests/test_compose.py

test: test-unit test-apex test-compose

check-context:
	python3 -B tests/check_build_context.py

check: lint test check-context

build:
	python3 -B scripts/development.py build

smoke:
	python3 -B scripts/development.py smoke

integration:
	python3 -B scripts/development.py integration

scan:
	python3 -B scripts/development.py scan

ci: check
	$(MAKE) build
