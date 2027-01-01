## ADDED Requirements

### Requirement: The gate is the one way out of nono
The agreed rules of a project in nono SHALL mediate `cl9-gate`, pinned to the installed executable by path, under a command sandbox as
open as nono allows: all files (but nono's own state), the network, and on macOS the keychain. The agent's own grants SHALL stay as
they were.

#### Scenario: Plain cl9
- **WHEN** the agent runs `cl9` inside nono
- **THEN** it runs in the agent's own sandbox

### Requirement: No override of the agent's reaches the gate
The rule SHALL name the calling project and SHALL pass on no `CL9_*` variable of the agent's environment.

#### Scenario: An override
- **WHEN** the agent sets `CL9_BD` and runs `cl9-gate task`
- **THEN** the `bd` on `PATH` runs

### Requirement: The gate's rule is the same whatever is registered
It SHALL depend neither on the registry nor on a `PATH`.

#### Scenario: Two shells
- **WHEN** `cl9 doctor` runs with two different `PATH`s, or after another project was registered
- **THEN** the rule is the same

### Requirement: The gate's rule is cl9's
`.cl9/nono.json` SHALL NOT have the rule, and it SHALL be no change the owner is asked about. `cl9 doctor` SHALL warn when it is out of
date and `--fix` SHALL rewrite it.

#### Scenario: Another installation
- **WHEN** the rule names a `cl9-gate` that is not the installed one
- **THEN** `cl9 doctor` says the rule is out of date, and `cl9 doctor --fix` rewrites it without a question

### Requirement: The sandbox is said on a permission error
An agent started in nono SHALL have `CL9_SANDBOX=nono`. When a `cl9` command fails on a permission error and the variable is set, cl9
SHALL add that `cl9-gate` is the way to other projects.

#### Scenario: Refused
- **WHEN** `cl9 -p OTHER send TEXT` runs inside nono
- **THEN** it exits 1 and names `cl9-gate`
