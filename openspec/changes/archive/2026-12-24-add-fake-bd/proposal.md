# Proposal

## Why

`make test` takes about 18 s, and roughly 10 s of that is real `bd` (`bd init` about 3.3 s for its
embedded Dolt database, `bd create` about 0.4 s per issue) building two playgrounds. cl9 itself is
about 0.05 s per call. A fast fake `bd`, like the fake Claude, keeps the suite quick as the lifecycle
story grows; one opt-in test keeps checking real `bd`.

## What Changes

- **New override `CL9_BD`** (default `bd`): the bd executable cl9 runs and checks for. This amends
  the "no per-tool overrides" rule: beads is a provider like the harness, and `CL9_BD` configures it
  the way `CL9_CLAUDE` does.
- **New `tests/e2e/bin/fake-bd`** (POSIX sh): `init` (creates `.beads/`, commits like real bd),
  `create <title> … --json`, `list`; issues kept in `.beads/issues.jsonl` inside the project.
- The sandbox sets `CL9_BD` to the fake; e2e tests call bd through the sandbox's bd.
- **One real-bd test**, marked `real_bd`, excluded from `make test` and `make e2e`, run with
  `make e2e-real`; skipped when `bd` is missing.

## Capabilities

### Modified Capabilities
- `global-state`: adds the configurable bd executable.
- `e2e-harness`: playground uses the fake bd; marker and target for the real-bd test.

## Impact

`src/cl9/env.py`, `beads.py`, `doctor.py`; `tests/e2e/` (fake, conftest, playground test);
`pyproject.toml` marker, `Makefile`; docs (design, ADR 0007, README Testing).
