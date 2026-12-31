.PHONY: test test-all typecheck e2e e2e-real e2e-sudo e2e-nono smoke vm-test vm-clean lint install ui ui-check ui-dev
UV ?= uv
# tests at the same time: 5 on CI, else as many as there are CPUs, at most 5
JOBS ?= $(if $(CI),5,auto)
PYTEST = $(UV) run pytest -q -n $(JOBS) --maxprocesses 5 --dist worksteal
NORMAL = not real_bd and not real_sudo and not real_nono and not real_restic
test: lint $(if $(CI),test-all,typecheck)  # the fast ones; on CI all
	$(if $(CI),,$(PYTEST) -m 'not slow and $(NORMAL)')
test-all: typecheck
	$(PYTEST) -m '$(NORMAL)'
typecheck:
	$(UV) run pyright
e2e:
	$(PYTEST) -m 'e2e and $(NORMAL)'
e2e-real:
	$(UV) run pytest -q -m real_bd
e2e-sudo:  # creates and removes Unix accounts: for CI and the VM, never on your own machine
	CL9_TEST_SUDO=1 $(UV) run pytest -q -m real_sudo tests/e2e/test_unix_user.py
e2e-nono:
	$(UV) run pytest -q -m real_nono
smoke:  # against the real tools (bd, restic, nono): before a release and on a test machine, never on CI
	$(UV) run pytest -q -m 'real_bd or real_restic or real_nono'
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
