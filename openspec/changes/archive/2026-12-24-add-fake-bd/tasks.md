# Tasks

## 1. cl9

- [x] 1.1 `env.bd()` (`CL9_BD`, default `bd`); `beads.py` and `doctor.py` run and check bd through it; verify a unit test that `init` runs `$CL9_BD init …`

## 2. Harness

- [x] 2.1 `tests/e2e/bin/fake-bd` (POSIX sh): `init` (`.beads/`, commit), `create <title> [--json]`, `list`; sandbox sets `CL9_BD` to it and exposes `sandbox.bd`; playground uses it; verify the playground test is under 1 s and no real bd runs
- [x] 2.2 `real_bd` marker, real-bd playground test, excluded from `make test`/`make e2e`, `make e2e-real`; verify `make e2e-real` passes and `make test` does not select it, and report the new `make test` time

## 3. Docs

- [x] 3.1 design.md, ADR 0007 and README Testing: `CL9_BD`, the fake bd, `make e2e-real`; the "no per-tool overrides" note amended
