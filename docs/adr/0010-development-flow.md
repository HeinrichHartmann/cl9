# ADR 0010: How cl9 is developed

**Date**: 2026-12-24
**Status**: Accepted, 2026-12-24

## Decision
- **ADRs record engineering decisions** (`adr/`). Product design may later live under `docs/`; it
  is not required now.
- **Larger or complex features are spec-driven**: an OpenSpec change (proposal, spec, design,
  tasks) is written and reviewed first, then implemented, usually by a subagent, against that
  spec. Small changes go straight to code.
- **Tests:** not test-driven, but every larger feature lands with tests. The main defence is
  end-to-end tests that exercise the important user journeys (ADR 0007); unit tests cover logic.
- **Gate:** `make test` passes locally before a commit; the full set (`make test-all`) runs in GitHub
  Actions on every push to main, and a red run is fixed first. There are no branches and no pull
  requests (changed 2026-12-31).
- An ADR gets an "Implementation status" section that says what is built.

## Consequences
+ Decisions, contracts and code stay traceable: ADR → OpenSpec spec → tests.
- Some ceremony for big features; small ones skip it.
