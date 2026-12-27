## MODIFIED Requirements

### Requirement: Global state lives in CL9_HOME
cl9 SHALL keep its own state that belongs to no single project (the project index, the schedule, the daemon's state,
lock and log) under one directory: `$CL9_HOME` when set, otherwise `~/.cl9`, and MUST NOT write its own global state
anywhere else. Skill installs are separate (next requirement). The launchd agent of `cl9 daemon install` SHALL be
written to `$CL9_LAUNCH_AGENTS`, by default `~/Library/LaunchAgents`, where launchd looks for it.

#### Scenario: Default location
- **WHEN** `CL9_HOME` is unset and cl9 writes global state
- **THEN** it is written under `~/.cl9`

#### Scenario: Overridden location
- **WHEN** `CL9_HOME` is set to a directory and cl9 writes global state
- **THEN** it is written under that directory and nothing is written under `~/.cl9`

#### Scenario: Tests and launchd
- **WHEN** the e2e suite runs
- **THEN** `CL9_LAUNCHCTL` and `CL9_LAUNCH_AGENTS` are set, and the real launchd and its folder are not touched

### Requirement: cl9 does not start cl9
No cl9 command SHALL start another cl9, except that `cl9 daemon install` has launchd start `cl9 daemon run`; `broadcast` and the
scheduler call the commands' functions, and the status hook needs no cl9 at all (ADR 0006). `CL9_BIN` is read only by the tests' fake Claude, for
its reply command.

#### Scenario: Many projects, one process
- **WHEN** `cl9 broadcast info` runs over three projects
- **THEN** no further cl9 process is started
