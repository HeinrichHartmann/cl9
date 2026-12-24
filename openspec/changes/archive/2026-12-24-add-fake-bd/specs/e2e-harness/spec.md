## ADDED Requirements

### Requirement: Fake bd stands in for beads
The harness SHALL provide a fast fake `bd` executable (`tests/e2e/bin/fake-bd`, POSIX sh), selected
through `CL9_BD`, supporting `init` (creates `.beads/` and commits it, like real bd), `create <title>`
(with `--json` output) and `list`, storing issues inside the project.

#### Scenario: Fake bd is fast
- **WHEN** the playground is built with the fake bd
- **THEN** no real `bd` process runs and the playground test takes under one second

### Requirement: Real bd is checked on demand
One end-to-end test SHALL build the playground with the real `bd`. It SHALL carry the `real_bd`
marker, be excluded from the default runs and run with `make e2e-real`, and be skipped when `bd` is
missing.

#### Scenario: Default run skips real bd
- **WHEN** `make test` runs
- **THEN** the `real_bd` test is not selected and no real `bd` process starts

## MODIFIED Requirements

### Requirement: Playground and old-project fixtures
The harness SHALL offer a realistic "playground" project (several wiki pages, at least one with an
invalid header, loose files, and seeded beads issues, through the fake bd by default) and an "old"
project on an older v2 standard (a standard-1 manifest without uuid and id, the legacy fenced cl9
section in `AGENTS.md`).

#### Scenario: Playground is realistic
- **WHEN** the playground fixture is created
- **THEN** `cl9 doctor` reports the invalid wiki page and `bd list` (the sandbox's bd) in that project shows the seeded issues

#### Scenario: Old project needs upgrading
- **WHEN** the old-project fixture is created
- **THEN** `cl9 doctor` reports pending migrations, and `cl9 doctor --fix --yes` migrates it to the current standard, registers it and removes the legacy section, without losing its own content

### Requirement: Marked, selectable and fast
End-to-end tests SHALL carry the `e2e` marker, SHALL be skipped (not failed) when `tmux` (or, for
the `real_bd` test, `bd`) is missing, and the default test suite SHALL finish in under 30 seconds on
the owner's machine.

#### Scenario: Selecting e2e tests
- **WHEN** the suite is run with `-m e2e`
- **THEN** only end-to-end tests run

#### Scenario: Missing tool
- **WHEN** `tmux` is not installed
- **THEN** tests needing it are reported as skipped with the reason
