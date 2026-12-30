# project-labels Specification

## Purpose

Per-project facts and commands that broadcast builds on: manifest labels, `info`, `run`, `doctor --json`, and `global ls` for the index as stored.

## Requirements

### Requirement: Manifest labels
The manifest SHALL accept a `[labels]` table of string keys to string values. Labels are
free-form; cl9 MUST NOT reject unknown keys or values. `status` is the label for active/inactive.
For selection, the manifest field `type` SHALL behave as a label `type` unless `[labels]` sets it.

#### Scenario: Labels are read
- **WHEN** a manifest has `[labels]` with `status = "active"` and `area = "home"`
- **THEN** `cl9 info --json` reports both labels and `type` among them

#### Scenario: Non-string label
- **WHEN** a label value is not a string
- **THEN** `cl9 doctor` reports an error naming the label

### Requirement: info shows this project
`cl9 info` SHALL print one line for the project found by walking up from the working directory:
uuid, name, type, labels, standard and path. `--json` SHALL print one JSON object with the same
fields. Outside a cl9 project it SHALL fail with a message.

#### Scenario: Inside a project
- **WHEN** `cl9 info --json` runs in a sub-folder of a registered project
- **THEN** it prints that project's uuid, name, labels and resolved path

### Requirement: run executes a command in the project
`cl9 run -- <cmd> [args]` SHALL run the command with the project root as working directory, via
`direnv exec <root>` when the root has an `.envrc` and `direnv` is available, and SHALL exit with
the command's exit code. It MUST NOT go through a shell; the user passes `sh -c` for that.

#### Scenario: Exit code passes through
- **WHEN** `cl9 run -- sh -c "exit 3"` runs in a project
- **THEN** cl9 exits 3

#### Scenario: Blocked .envrc
- **WHEN** direnv refuses the project's `.envrc` and `cl9 run -- <cmd>` runs
- **THEN** it fails with direnv's reason and the command does not run

#### Scenario: Working directory is the root
- **WHEN** `cl9 run -- pwd` runs in a sub-folder
- **THEN** it prints the project root

### Requirement: list shows all projects
`cl9 list` SHALL print each project in the index from any folder, in order of names: name from its manifest or
`(manifest missing)`, the short uuid (`--json`: the whole one), what its agent is doing (as `cl9 info` reports it, `-` when it is not running) and
path, without running commands in projects. `--json` SHALL print the same as an array.

#### Scenario: Missing manifest
- **WHEN** a registered folder no longer has a manifest
- **THEN** `cl9 list` still lists its uuid and path, marked `(manifest missing)`

### Requirement: Lists of a project's things
`cl9 task list`, `cl9 wiki list` and `cl9 presentation list` SHALL list the current project's tasks,
wiki pages and presentations as the UI has them, and SHALL accept `--json` and run under `broadcast`
without a prompt. `task list` SHALL work the same for every tasks provider and show closed tasks only
with `--all`.

#### Scenario: Tasks
- **WHEN** a project has a task in progress, a blocked one, an open one and a closed one, and `cl9 task list` runs
- **THEN** the first three are listed in this order

#### Scenario: No tasks provider
- **WHEN** the provider is `none`
- **THEN** `cl9 task list` fails and says so

### Requirement: doctor reports as JSON
`cl9 doctor --json` SHALL print one JSON object: `result` (worst severity) and `findings`
(each with `part`, `severity`, `text`), with the same exit code as without `--json`. With `--fix` it is what is
left, and what was done goes to stderr.

#### Scenario: Findings as JSON
- **WHEN** `cl9 doctor --json` runs in a project with one warning
- **THEN** stdout parses as JSON with `result = "warn"` and that finding
