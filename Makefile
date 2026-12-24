.PHONY: test e2e lint install
UV ?= uv
test:
	$(UV) run pytest -q
e2e:
	$(UV) run pytest -q -m e2e
lint:
	$(UV) run ruff check .
install:
	$(UV) tool install --force --reinstall .
