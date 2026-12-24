## ADDED Requirements

### Requirement: The bd executable is configurable
Wherever cl9 runs `bd` or checks that it is installed, it SHALL use `$CL9_BD` when set, otherwise
`bd`. Like `CL9_CLAUDE`, this only configures the tasks provider; it adds no other behaviour.

#### Scenario: Fake bd under test
- **WHEN** `CL9_BD` points to another executable and `cl9 init --tasks-provider beads` runs
- **THEN** that executable is run as `<CL9_BD> init …` and no `bd` from PATH is started
