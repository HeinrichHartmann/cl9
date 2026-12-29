.PHONY: test typecheck e2e e2e-real e2e-sudo e2e-nono vm-test vm-clean lint install ui ui-check ui-dev
UV ?= uv
test: typecheck
	$(UV) run pytest -q
typecheck:
	$(UV) run pyright
e2e:
	$(UV) run pytest -q -m 'e2e and not real_bd and not real_sudo and not real_nono'
e2e-real:
	$(UV) run pytest -q -m real_bd
e2e-sudo:  # creates and removes Unix accounts: for CI and the VM, never on your own machine
	CL9_TEST_SUDO=1 $(UV) run pytest -q -m real_sudo tests/e2e/test_unix_user.py
e2e-nono:
	$(UV) run pytest -q -m real_nono
vm-test:  # the same in a Debian VM on this machine (needs Lima)
	tests/vm/run.sh make e2e-sudo
vm-clean:
	limactl delete --force cl9-test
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
