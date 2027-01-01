## ADDED Requirements

### Requirement: The gate is the one way out of nono
The agreed rules of a project in nono SHALL mediate `cl9-gate`, pinned to the installed executable by path, under a command sandbox
that may write the folders of this machine's projects. The agent's own rules SHALL stay as they were.

#### Scenario: Plain cl9
- **WHEN** the agent runs `cl9` inside nono
- **THEN** it runs in the agent's own sandbox

### Requirement: The agent chooses nothing of the gate's surroundings
The rule SHALL name the calling project and the `PATH` of the gate, and SHALL pass on no `CL9_*` variable of the agent's environment.

#### Scenario: An override
- **WHEN** the agent sets `CL9_BD` and runs `cl9-gate task`
- **THEN** the `bd` of the gate's `PATH` runs

### Requirement: The gate's rule is cl9's
`.cl9/nono.json` SHALL NOT have the rule, and it SHALL be no change the owner is asked about. `cl9 doctor` SHALL warn when it is out of
date and `--fix` SHALL rewrite it.

#### Scenario: A new project
- **WHEN** another project is registered after the rule was written
- **THEN** `cl9 doctor` says the rule is out of date, and `cl9 doctor --fix` rewrites it without a question

### Requirement: The sandbox is said on a permission error
An agent started in nono SHALL have `CL9_SANDBOX=nono`. When a `cl9` command fails on a permission error and the variable is set, cl9
SHALL add that `cl9-gate` is the way to other projects.

#### Scenario: Refused
- **WHEN** `cl9 -p OTHER send TEXT` runs inside nono
- **THEN** it exits 1 and names `cl9-gate`
