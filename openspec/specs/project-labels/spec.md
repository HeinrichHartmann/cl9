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
id, name, type, labels, standard and path. `--json` SHALL print one JSON object with the same
fields. Outside a cl9 project it SHALL fail with a message.

#### Scenario: Inside a project
- **WHEN** `cl9 info --json` runs in a sub-folder of a registered project
- **THEN** it prints that project's id, name, labels and resolved path

### Requirement: run executes a command in the project
`cl9 run -- <cmd> [args]` SHALL run the command with the project root as working directory, via
`direnv exec <root>` when the root has an `.envrc` and `direnv` is available, and SHALL exit with
the command's exit code. It MUST NOT go through a shell; the user passes `sh -c` for that.

#### Scenario: Exit code passes through
- **WHEN** `cl9 run -- sh -c "exit 3"` runs in a project
- **THEN** cl9 exits 3

#### Scenario: Working directory is the root
- **WHEN** `cl9 run -- pwd` runs in a sub-folder
- **THEN** it prints the project root

### Requirement: global ls lists the index
`cl9 global ls` SHALL print each index entry (id, name from its manifest or `(manifest missing)`,
path) without running commands in projects. `cl9 ls` SHALL no longer exist.

#### Scenario: Missing manifest
- **WHEN** a registered folder no longer has a manifest
- **THEN** `cl9 global ls` still lists its id and path, marked `(manifest missing)`

### Requirement: doctor reports as JSON
`cl9 doctor --json` SHALL print one JSON object: `result` (worst severity) and `findings`
(each with `severity`, `check`, `message`, `fix`), with the same exit code as without `--json`.

#### Scenario: Findings as JSON
- **WHEN** `cl9 doctor --json` runs in a project with one warning
- **THEN** stdout parses as JSON with `result = "warn"` and that finding
