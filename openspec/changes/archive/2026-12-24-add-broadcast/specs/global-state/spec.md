## MODIFIED Requirements

### Requirement: The cl9 executable is configurable
Wherever cl9 or a test helper calls cl9 again (e.g. `broadcast`, the fake's reply command), it SHALL
use `$CL9_BIN` when set, otherwise the running build as `<python> -m cl9` (`sys.executable`), so
the call works from any working directory and runs the same cl9. (Status hooks need no cl9 at all,
ADR 0006.)

#### Scenario: Dev build under test
- **WHEN** `CL9_BIN` points to a cl9 build and a cl9 helper calls back into cl9
- **THEN** that build runs, not the installed `cl9`

#### Scenario: No override
- **WHEN** `CL9_BIN` is unset and `broadcast` runs a command in another folder
- **THEN** the child is `<python> -m cl9`, the same build as the parent
