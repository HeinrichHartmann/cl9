.PHONY: test typecheck e2e e2e-real e2e-sudo lint install ui ui-check ui-dev
UV ?= uv
test: typecheck
	$(UV) run pytest -q
typecheck:
	$(UV) run pyright
e2e:
	$(UV) run pytest -q -m 'e2e and not real_bd and not real_sudo'
e2e-real:
	$(UV) run pytest -q -m real_bd
e2e-sudo:  # creates and removes Unix accounts: CI only
	CL9_TEST_SUDO=1 $(UV) run pytest -q -m real_sudo tests/e2e/test_unix_user.py
lint:
	$(UV) run ruff check .
install:
	$(UV) tool install --force --reinstall .
ui:
	npm --prefix ui ci --no-fund --no-audit
	npm --prefix ui run build
ui-check: ui  # frontend tests, and the committed build is the one the sources give
	npm --prefix ui test
	test -z "$$(git status --porcelain src/cl9/ui/static)" || { git status --short src/cl9/ui/static; exit 1; }
ui-dev:
	npm --prefix ui run dev
