# standard-6 Specification

## Purpose

The standard with the manifest at the root, and the migration to it (ADR 0030 §2).

## Requirements

### Requirement: The manifest is cl9.toml at the root
A project's manifest SHALL be `cl9.toml` in the project's folder. cl9 SHALL find projects by that file, and SHALL NOT read
`.cl9/project.toml` except in the migration to standard 6. `.cl9/` SHALL hold internals only and stay ignored by git.

#### Scenario: A standard-5 project
- **WHEN** `cl9 doctor --fix` runs on a project with `.cl9/project.toml` and `standard = 5`
- **THEN** `cl9.toml` exists with the same settings and `standard = 6`, `.cl9/project.toml` is gone, and `doctor` names `cl9.toml` as not committed

### Requirement: Snapshot names
The migration SHALL rename `[backup]` to `[snapshot]` and the files `secrets/BACKUP_RESTIC_PASSWORD`, `BACKUP_AWS_ACCESS_KEY_ID`,
`BACKUP_AWS_SECRET_ACCESS_KEY` to `SNAPSHOT_…`, keeping their contents and modes.

#### Scenario: A project with a backup
- **WHEN** a project with `[backup] provider = "restic"` and the three secrets is migrated
- **THEN** its manifest has `[snapshot]` with the same location and exclude, and `cl9 secrets list` shows the `SNAPSHOT_` names only

### Requirement: Ids cl9 got back are state
`tasks.project` and `parent_uuid` SHALL move from the manifest to `.cl9/state.json`.

#### Scenario: A Todoist project
- **WHEN** a project with `[tasks] provider = "todoist"` and `project = "123"` is migrated
- **THEN** `cl9.toml` has no `project` under `[tasks]`, and `state.json` has `{"tasks": {"project": "123"}}`
