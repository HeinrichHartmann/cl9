# tasks Specification

## Purpose

Where a project's tasks live when that is not beads, and what cl9 does there. beads itself is covered by
`project-index` (init) and `ui`.

## Requirements

### Requirement: Tasks can live in a Todoist project
With provider `todoist` and no project id recorded, `cl9 init` and `cl9 doctor --fix --yes` SHALL create a
Todoist project with the cl9 project's name and record its id as `[tasks] project`. No beads tracker SHALL
be created. The generated `.cl9/AGENTS.md` SHALL tell agents how to use that project.

#### Scenario: Fresh project
- **WHEN** `cl9 init --tasks todoist` runs
- **THEN** the Todoist project exists, its id is in the manifest and in `.cl9/AGENTS.md`, and there is no `.beads/`

#### Scenario: Switched later
- **WHEN** a project's provider is changed to `todoist` and `cl9 doctor --fix --yes` runs
- **THEN** it has a Todoist project, and an existing `.beads/` is unchanged

### Requirement: The owner's Todoist projects are not taken over
When a Todoist project with the same name exists, cl9 SHALL create and record nothing, and SHALL report
the id to write into the manifest to use it. cl9 MUST NOT change or delete projects or tasks.

#### Scenario: Name taken
- **WHEN** the account has a project `Health` and `cl9 init --name health --tasks todoist` runs
- **THEN** the project is initialised, the plan names the existing id, and Todoist is unchanged

### Requirement: Todoist through td only
cl9 SHALL use the `td` CLI (`$CL9_TD` when set) with its login and store no token. `cl9 doctor` SHALL
report a missing `td`, a missing project id, and a project that cannot be read.

#### Scenario: Not logged in
- **WHEN** `td` has no login and `cl9 doctor --fix --yes` runs
- **THEN** the Todoist step is skipped with the reason and the other repairs run

### Requirement: Todoist tasks in the UI
The UI SHALL show the project's open tasks and those completed in the last 90 days on the same board as
beads tasks, with the labels `in_progress` and `blocked` as their columns, and follow changes within 30
seconds while a browser is connected. It SHALL serve comments only for tasks of that project.

#### Scenario: Added on the phone
- **WHEN** a task is added in Todoist while the board is open
- **THEN** it appears without a reload

#### Scenario: Todoist unreachable
- **WHEN** a `td` call fails
- **THEN** the last good list stays, or the reason is shown when there is none
