# isolation Specification

## Purpose

TBD - created by archiving change add-unix-user-isolation. Update Purpose after archive.

## Requirements

### Requirement: Isolation is declared and never weaker than declared
The manifest's `[isolation] provider` SHALL be `none` (default) or `unix-user`. When the declared isolation is not in place, or
unknown, cl9 SHALL NOT start the agent. A project whose folder belongs to a cl9 account SHALL NOT run without that account,
whatever its manifest says.

#### Scenario: Not set up yet
- **WHEN** a project declares `unix-user` and `cl9 start` runs before it was set up
- **THEN** it exits 1, names `cl9 doctor --fix --yes`, and nothing runs

#### Scenario: Agent edits the manifest
- **WHEN** an isolated project's manifest is changed to `provider = "none"`
- **THEN** `cl9 start` refuses

### Requirement: Setup needs approval
`cl9 doctor --fix --yes` SHALL print every command that needs root and run none before the user has agreed on a terminal; when
cl9 was started as root it SHALL NOT ask. `--fix` without `--yes` SHALL run none.

#### Scenario: No terminal
- **WHEN** it runs without a terminal and not as root
- **THEN** it prints the commands, exits 1, and nothing has changed

#### Scenario: With sudo
- **WHEN** `sudo cl9 doctor --fix --yes` runs
- **THEN** it does not ask, and the index still belongs to the user who called sudo

### Requirement: A Unix user per project
The setup SHALL create the user `cl9-<name>` with the project's uuid in its comment, move the project to
`/home/cl9-<name>/project`, give it to that user, keep it open to the operator and closed to others, and update the index. It
SHALL refuse an account or a folder that is not this project's, a running agent, and folders that cannot be moved safely.

#### Scenario: Two projects
- **WHEN** two projects are set up
- **THEN** neither user can read the other's project, and the operator can read and write both

#### Scenario: Again
- **WHEN** it runs a second time
- **THEN** there is nothing to approve

### Requirement: Project code runs as the project's user
The agent, `cl9 run` and every program cl9 starts in the project's folder SHALL run as the project's user, without the operator's
variables. `cl9 start`, `info` and `send` by the operator SHALL work as without isolation.

#### Scenario: Agent
- **WHEN** the operator runs `cl9 start` and `cl9 send` in an isolated project
- **THEN** the agent's process belongs to the project's user, its state is recognised, and the text arrives
