## MODIFIED Requirements

### Requirement: Global state lives in CL9_HOME
cl9 SHALL keep its own state that belongs to no single project (the project index, the owner's `cron.toml` and
`daemon.toml`, and in `state/` the daemon's state and lock) under one directory: `$CL9_HOME` when set, otherwise `~/.cl9`, and MUST
NOT write its own global state anywhere else. Skill installs are separate (next requirement). The launchd agent of `cl9 daemon install` SHALL be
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

## ADDED Requirements

### Requirement: Logs are in the cache folder
Logs, which may be lost, SHALL be in the cache folder: `$CL9_HOME/cache` when `CL9_HOME` is set, otherwise
`$XDG_CACHE_HOME/cl9`, by default `~/.cache/cl9`.

#### Scenario: Cache deleted
- **WHEN** the cache folder is deleted while the daemon is stopped
- **THEN** nothing is sent twice, and the logs start anew
