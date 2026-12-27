# tasks Specification

## Purpose

Where a project's tasks live when that is not beads, and what cl9 does there. beads itself is covered by
`project-index` (init) and `ui`.

## Requirements

### Requirement: Tasks can live in a Todoist project
With provider `todoist` and no project id recorded, `cl9 init` and `cl9 doctor --fix` SHALL create a
Todoist project with the cl9 project's name and record its id as `[tasks] project`. No beads tracker SHALL
be created. The generated `.cl9/AGENTS.md` SHALL tell agents how to use that project.

#### Scenario: Fresh project
- **WHEN** `cl9 init --tasks todoist` runs
- **THEN** the Todoist project exists, its id is in the manifest and in `.cl9/AGENTS.md`, and there is no `.beads/`

#### Scenario: Switched later
- **WHEN** a project's provider is changed to `todoist` and `cl9 doctor --fix` runs
- **THEN** it has a Todoist project, and an existing `.beads/` is unchanged

### Requirement: The owner's Todoist projects are not taken over
When a Todoist project with the same name exists, cl9 SHALL create and record nothing, and SHALL report
the id to write into the manifest to use it. cl9 MUST NOT change or delete projects or tasks.

#### Scenario: Name taken
- **WHEN** the account has a project `Health` and `cl9 init --name health --tasks todoist` runs
- **THEN** the project is initialised, what is left names the existing id, and Todoist is unchanged

### Requirement: Todoist through td only
cl9 SHALL use the `td` CLI (`$CL9_TD` when set) with its login and store no token. `cl9 doctor` SHALL
report a missing `td`, a missing project id, and a project that cannot be read.

#### Scenario: Not logged in
- **WHEN** `td` has no login and `cl9 doctor --fix` runs
- **THEN** nothing is created there, the other repairs run, and the reason is in what is left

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

### Requirement: Tasks can live in a Linear project
With provider `linear` and no project id recorded, `cl9 init` and `cl9 doctor --fix` SHALL create a Linear
project with the cl9 project's name and record its id as `[tasks] project`. When a project with that name
exists, or the workspace has several teams and none is configured for the `linear` CLI, cl9 SHALL create and
record nothing and SHALL report what to set. cl9 MUST NOT change or delete existing projects or tasks.

#### Scenario: One team
- **WHEN** `cl9 init --tasks linear` runs and the workspace has one team
- **THEN** the Linear project exists in that team, and its id is in the manifest and in `.cl9/AGENTS.md`

#### Scenario: Several teams
- **WHEN** the workspace has several teams, and `cl9 doctor --fix` runs before and after `team_id` is set in `.linear.toml`
- **THEN** the first run creates nothing and names the setting; the second creates the project in that team

### Requirement: Linear through the linear CLI only
cl9 SHALL use the `linear` CLI (`$CL9_LINEAR` when set) with its login, in the project's folder and environment,
and store no key. `cl9 doctor` SHALL report a missing `linear`, a missing project id, and a project that is in
the trash or cannot be read.

#### Scenario: Not logged in
- **WHEN** `linear` has no login and `cl9 doctor --fix` runs
- **THEN** nothing is created there, the other repairs run, and the reason is in what is left

### Requirement: Linear tasks in the UI
The UI SHALL show the project's open tasks and those closed in the last 90 days: started ones as in progress,
open ones with an open blocker as blocked. It SHALL follow changes within 30 seconds while a browser is
connected, read all tasks again only when one has changed or 5 minutes have passed, and serve comments only
for tasks of that project.

#### Scenario: Blocker closed
- **WHEN** the only blocker of an open task is completed in Linear
- **THEN** the task is no longer in the blocked column

#### Scenario: Linear unreachable
- **WHEN** a `linear` call fails
- **THEN** the last good list stays, or the reason is shown when there is none
