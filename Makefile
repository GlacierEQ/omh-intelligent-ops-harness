.PHONY: install lint test check

install:
	uv sync --locked

lint:
	bash -n scripts/run-harness.sh tests/self-test.sh
	shellcheck scripts/run-harness.sh tests/self-test.sh
	uv run ruff check scripts tests

test:
	uv run pytest tests/test_omh_run.py

check: lint test
