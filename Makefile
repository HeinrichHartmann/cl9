.PHONY: test lint install
UV ?= uv
test:
	$(UV) run pytest -q
lint:
	$(UV) run ruff check .
install:
	$(UV) tool install --force --reinstall .
