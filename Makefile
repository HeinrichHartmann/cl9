.PHONY: test e2e e2e-real lint install
UV ?= uv
test:
	$(UV) run pytest -q
e2e:
	$(UV) run pytest -q -m 'e2e and not real_bd'
e2e-real:
	$(UV) run pytest -q -m real_bd
lint:
	$(UV) run ruff check .
install:
	$(UV) tool install --force --reinstall .
