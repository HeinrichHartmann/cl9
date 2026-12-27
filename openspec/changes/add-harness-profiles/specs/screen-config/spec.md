## MODIFIED Requirements

### Requirement: One master launch command line
The agent's `command()` SHALL return `wrap`, then `direnv exec <root>` per the
project-environment rule (`<root>/.envrc` exists and `direnv` is on PATH), then the profile's `wrap`, the
harness (`CL9_CLAUDE` applied), `--resume <session>` unless `[master] session` is empty, and the profile's `args`. cl9 SHALL build the master's command line only there. The editor pane command SHALL
run under the same rule (`direnv exec <root> sh -c <editor>`).

#### Scenario: All parts
- **WHEN** `wrap = ["caffeinate", "-i"]`, the root has `.envrc`, direnv is on PATH, and `[master] session = "abc"`
- **THEN** the argv is `caffeinate -i direnv exec <root> <claude> --resume abc` plus the profile's `args`

#### Scenario: Nothing extra
- **WHEN** `wrap` is empty and there is no `.envrc`
- **THEN** the argv is the resume command alone

#### Scenario: No session
- **WHEN** `[master] session` is empty and `wrap` is empty
- **THEN** the argv is the harness executable alone (`claude`, or `CL9_CLAUDE`)
