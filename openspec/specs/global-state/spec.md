# global-state Specification

## Purpose

Defines where cl9 keeps state that belongs to no single project, how that location is overridden,
and that cl9 assumes no common root folder for projects.

## Requirements

### Requirement: Global state lives in CL9_HOME
cl9 SHALL keep its own state that belongs to no single project (the project index and future global
files) under one directory: `$CL9_HOME` when set, otherwise `~/.cl9`, and MUST NOT write its own
global state anywhere else. Skill installs are separate (next requirement).

#### Scenario: Default location
- **WHEN** `CL9_HOME` is unset and cl9 writes global state
- **THEN** it is written under `~/.cl9`

#### Scenario: Overridden location
- **WHEN** `CL9_HOME` is set to a directory and cl9 writes global state
- **THEN** it is written under that directory and nothing is written under `~/.cl9`

### Requirement: No projects root is assumed
cl9 SHALL NOT assume that projects live under a common root folder and SHALL NOT scan folders to
find projects. A project is any folder with `.cl9/project.toml` that is registered in the index,
wherever it is. The `CL9_ROOT` environment variable SHALL have no effect.

#### Scenario: Project outside the usual folder
- **WHEN** a project is created with `cl9 init` in an arbitrary directory (for example a temp folder)
- **THEN** cl9 treats it as a project like any other

#### Scenario: CL9_ROOT is ignored
- **WHEN** `CL9_ROOT` is set and a cl9 command runs
- **THEN** its behaviour is the same as without `CL9_ROOT`

### Requirement: Skill installs follow CL9_SKILL_HOME
cl9 SHALL install its skill under `$CL9_SKILL_HOME/.agents/skills` with the link in
`$CL9_SKILL_HOME/.claude/skills`, where `CL9_SKILL_HOME` defaults to `HOME`.

#### Scenario: Overridden skill location
- **WHEN** `CL9_SKILL_HOME` is set and `cl9 skill install` runs
- **THEN** the skill and its link are created under that directory and nothing under the real `~/.agents` or `~/.claude`

### Requirement: The Claude executable is configurable
Wherever cl9 builds a Claude command line (today: a master session's resume command), it SHALL put
`$CL9_CLAUDE` in place of `claude` when that variable is set. The substitution happens when the
command line is built for running; the manifest always stores the plain `claude` command.

#### Scenario: Resume command uses the override
- **WHEN** `CL9_CLAUDE` points to another executable and a master session's resume command is built
- **THEN** the command starts with that executable and keeps the same arguments, and the manifest still records `claude`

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

### Requirement: cl9 never relies on HOME being redirected
cl9's isolation SHALL come only from its own overrides; it MUST NOT require changing `HOME`, `PATH`
or git configuration to run against a separate state.

#### Scenario: Normal environment, separate state
- **WHEN** a command runs with only `CL9_HOME`, `CL9_SKILL_HOME`, `CL9_CLAUDE` and `CL9_BIN` set to sandbox values
- **THEN** it reads and writes only sandbox cl9 state, and uv, git and other tools behave as usual

### Requirement: The bd executable is configurable
Wherever cl9 runs `bd` or checks that it is installed, it SHALL use `$CL9_BD` when set, otherwise
`bd`. Like `CL9_CLAUDE`, this only configures the tasks provider; it adds no other behaviour.

#### Scenario: Fake bd under test
- **WHEN** `CL9_BD` points to another executable and `cl9 init --tasks-provider beads` runs
- **THEN** that executable is run as `<CL9_BD> init …` and no `bd` from PATH is started
