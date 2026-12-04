.PHONY: install lint test check

install:
	uv sync --locked

lint:
	bash -n scripts/run-harness.sh scripts/verify-real-code.sh tests/self-test.sh
	shellcheck scripts/run-harness.sh scripts/verify-real-code.sh tests/self-test.sh
	uv run ruff check scripts tests
	uv run python scripts/real_code_gate.py . --check-foundation

test:
	uv run pytest tests/test_omh_run.py tests/test_real_code_gate.py

check: lint test
