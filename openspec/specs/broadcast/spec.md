# broadcast Specification

## Purpose

Running one cl9 command across many projects: selecting targets from the index, confirming changing commands, executing per project, reporting, and aggregating JSON. The only cross-project code path (ADR 0005).

## Requirements

### Requirement: Target selection
`cl9 broadcast` SHALL select from the index: an optional comma-separated id list and/or one
`-l key=value` equality selector; both given means both must match. Default is all registered
projects. Unknown ids SHALL be an error before anything runs.
A `-l key=value` selector matches only projects that have that label with that value; a project
without the label does not match (kubectl equality semantics).

#### Scenario: By label
- **WHEN** `cl9 broadcast -l status=active --yes info` runs on a portfolio with two active projects
- **THEN** exactly those two run `info`

#### Scenario: Project without the label
- **WHEN** a project has no `status` label and `-l status=active` is given
- **THEN** it is not selected

#### Scenario: Unknown id
- **WHEN** `cl9 broadcast 99 --yes info` runs and id 99 is not in the index
- **THEN** it fails without running anything

### Requirement: Skipped targets
Targets whose manifest is missing, or whose standard is older than this cl9's (reason: "needs
`cl9 doctor --fix`"), SHALL be reported as skipped and not run. `doctor` is the exception: it runs
on every target with a manifest, so `cl9 broadcast doctor --fix` upgrades all projects.

#### Scenario: Old standard is skipped
- **WHEN** one target has `standard = 1` and `cl9 broadcast info` runs
- **THEN** it is reported as skipped with "needs `cl9 doctor --fix`" and the others still run

#### Scenario: doctor --fix upgrades every project
- **WHEN** one target has `standard = 1` and `cl9 broadcast --yes doctor --fix --yes` runs
- **THEN** that project is migrated to the current standard

### Requirement: Read-only and changing commands
cl9 SHALL classify commands as read-only (`info`; `doctor` without `--fix`) or changing
(everything else, including `run` and `doctor --fix`). The classification lives in one table in
the code.

#### Scenario: Classification
- **WHEN** `broadcast doctor` and `broadcast doctor --fix --yes` are resolved
- **THEN** the first is read-only and the second is changing

### Requirement: Confirmation
`broadcast` SHALL print the resolved targets (id, name) and the command. For changing commands it
SHALL then ask once; `--yes` skips the question; without a terminal and without `--yes` it SHALL
fail without running. Read-only commands SHALL run without asking.

#### Scenario: No tty, no --yes
- **WHEN** `cl9 broadcast run -- true` runs with stdin not a terminal
- **THEN** it prints the targets, runs nothing and exits non-zero

#### Scenario: Read-only needs no --yes
- **WHEN** `cl9 broadcast info` runs with stdin not a terminal
- **THEN** it runs `info` in every target

### Requirement: Per-project execution
For each target in id order, `broadcast` SHALL run `cl9 <cmd> [args]` as a subprocess (the cl9
executable per global-state) with the project root as working directory, stdin from `/dev/null`,
and through the project-environment rule (`direnv exec <root>` when `<root>/.envrc` exists and
`direnv` is on PATH; otherwise plainly).
Each output line SHALL be prefixed with the project's id and name.

#### Scenario: A prompting child does not hang
- **WHEN** `cl9 broadcast --yes doctor --fix` runs (no `--yes` for doctor) and a project has repairs
- **THEN** that child reads EOF, prints its plan only, and broadcast continues per its rule

### Requirement: Arguments and nesting
Arguments after `<cmd>`, including `--`, SHALL reach the command unchanged. `broadcast` MUST
refuse `broadcast` as `<cmd>`.

#### Scenario: Arguments pass through
- **WHEN** `cl9 broadcast --yes run -- sh -c "echo hi"` runs
- **THEN** each project runs `cl9 run -- sh -c "echo hi"` and prints `hi`

#### Scenario: No nesting
- **WHEN** `cl9 broadcast broadcast info` runs
- **THEN** it fails without running anything

### Requirement: Failure handling
For changing commands `broadcast` SHALL stop at the first non-zero exit unless `--keep-going`;
read-only commands always keep going.

#### Scenario: Read-only keeps going
- **WHEN** `cl9 broadcast doctor` runs and the first of three projects has errors
- **THEN** all three run and the summary shows 1 failed

#### Scenario: Stops at first failure
- **WHEN** `cl9 broadcast --yes run -- false` runs on three projects
- **THEN** only the first runs and the summary shows 1 failed, 2 not run

#### Scenario: Keep going
- **WHEN** the same runs with `--keep-going`
- **THEN** all three run and the summary shows 3 failed

### Requirement: Summary and exit code
`broadcast` SHALL end with a summary of ok / failed / skipped / not run, and exit non-zero when
any target failed.

#### Scenario: One failure
- **WHEN** one of three targets exits non-zero under `--keep-going`
- **THEN** the summary shows 2 ok, 1 failed and broadcast exits non-zero

### Requirement: JSON aggregation
With `--json`, `broadcast` SHALL first check that the command supports JSON (`info`, `doctor`;
not `run`) and otherwise fail before running anything. It SHALL pass `--json` to the command, print no prefixes or prompts on
stdout, and print one JSON array of `{id, name, path, exit, result}` where `result` is the
command's parsed JSON output (null when it is not JSON). For changing commands `--json` requires
`--yes`.

#### Scenario: Portfolio as JSON
- **WHEN** `cl9 broadcast --yes --json info` runs
- **THEN** stdout is one JSON array with one `info` object per project

#### Scenario: Command without JSON
- **WHEN** `cl9 broadcast --yes --json run -- true` runs
- **THEN** it fails before running anything
