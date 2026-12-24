.PHONY: test typecheck e2e e2e-real lint install ui ui-dev
UV ?= uv
test: typecheck
	$(UV) run pytest -q
typecheck:
	$(UV) run pyright
e2e:
	$(UV) run pytest -q -m 'e2e and not real_bd'
e2e-real:
	$(UV) run pytest -q -m real_bd
lint:
	$(UV) run ruff check .
install:
	$(UV) tool install --force --reinstall .
ui:
	npm --prefix ui ci --no-fund --no-audit
	npm --prefix ui run build
ui-dev:
	npm --prefix ui run dev
