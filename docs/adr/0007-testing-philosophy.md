# ADR 0007: Testing philosophy

**Date**: 2026-12-24
**Status**: Accepted; built, 2026-12-24

## Context
cl9 is mostly wiring: it creates files, calls git, `bd`, `direnv` and a screen manager, and moves
state between projects. The failures we have actually hit were wiring failures (bd auto-commit,
nested repos, symlinked folders), found only on the owner's live portfolio. Coverage numbers would
not have caught them.

## Decision
- **End-to-end tests come first.** A harness (OpenSpec change `add-e2e-test-harness`) runs real cl9
  commands as processes against throw-away portfolios in a sandbox, with real git, a
  private tmux server as screen manager, a fake Claude and a fake `bd`; one opt-in test
  (`make e2e-real`) runs the real `bd`. One lifecycle story test grows with each
  feature (create, check, repair/upgrade, index, broadcast, start, messages, status).
- **Through `broadcast` where possible.** Local commands are exercised by running them via
  `broadcast`; separate local-only e2e tests only where behaviour differs.
- **Unit tests for logical units**: parsing, selectors, plan building, section/pointer rendering,
  migrations. Fast, no processes.
- **No coverage targets.** The goal is confidence that there are no silly breakages, not a number.
- **Never real Claude, never the owner's state.** Tests use only the cl9 overrides (`CL9_HOME`, `CL9_SKILL_HOME`, `CL9_CLAUDE`, `CL9_BD`, `CL9_BIN`); `CL9_CLAUDE` and `CL9_BD` only configure a provider's executable, never a redirected `HOME`.
- **Fast**: the whole suite under 30 s; e2e marked (`-m e2e`) and skipped, not failed, when `tmux`
  (or, for `real_bd`, `bd`) is missing.
- **Fakes on CI, real tools in a smoke test** (2026-12-31). Every outside tool cl9 calls has a fake in
  `tests/e2e/bin/`: a small executable under the tool's name that answers simply and records the arguments
  it got, so a test checks cl9's side of the contract (arguments, answers, errors). `make test`, `make
  test-all` and CI use only fakes and need no tool installed. Tests against the real tool are marked
  `real_<tool>` (`real_bd`, `real_restic`, `real_nono`), skipped when the tool does not run, and run together
  by `make smoke`: before a release and on a test machine, never on CI. Each fake is kept honest by at least
  one smoke test against its real tool.
- **Spec-driven**: new behaviour starts as an OpenSpec change whose scenarios become the tests.

## Consequences
+ Wiring bugs surface in CI-like runs instead of on the live portfolio.
+ One harness, one story; features add a stage instead of a new test setup.
- The fake Claude must be kept honest with real Claude's hook behaviour (ADR 0006).
- e2e tests depend on tmux; the real-bd check is opt-in, so bd drift shows only when it is run.
- The fake bd must be kept honest with real bd (`make e2e-real`).

## Implementation status (2026-12-24)
- **Built:** e2e harness (sandbox via `CL9_HOME`, `CL9_SKILL_HOME`, `CL9_CLAUDE`, `CL9_BIN`, `CL9_BD`; private tmux server; fake Claude and fake bd; portfolio builder), unit tests, opt-in real-bd test (`make e2e-real`), pyright on `src` (`make typecheck`, part of `make test`), GitHub Actions on PRs and main with `test` required to merge. OpenSpec: `e2e-harness`, `global-state`.
