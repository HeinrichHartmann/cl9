# global-doctor Specification

## Purpose

Health of the project index: stale entries (missing folder or manifest, uuid mismatch), tombstones, and how tombstoned entries are ignored (ADR 0005 §7).

## Requirements

### Requirement: Index health checks
`cl9 global doctor` SHALL check each live (not tombstoned) index entry, reading manifests but
running nothing in projects:
error when the folder is missing, when it has no manifest, or when the manifest's uuid differs from
the entry's; warn when two live entries' manifests share a name. It SHALL exit 1 when any error is
found, 0 otherwise.

#### Scenario: Deleted folder
- **WHEN** a registered project's folder has been deleted
- **THEN** `cl9 global doctor` reports an error naming its id and path and exits 1

#### Scenario: Tombstoned entries are not checked
- **WHEN** the only stale entry is already tombstoned
- **THEN** `cl9 global doctor` reports nothing for it and exits 0

#### Scenario: Healthy index
- **WHEN** every entry's folder has a manifest with the entry's uuid and names are unique
- **THEN** it reports no findings and exits 0

### Requirement: Tombstones
`cl9 global doctor --fix` SHALL print the plan (one tombstone per erroring entry) and change
nothing; with `--yes` it SHALL copy the index to `$CL9_HOME/backups/<ts>/index.toml`, then mark each
such entry `removed = "<iso-time>"`. Tombstoned entries SHALL stay in the file and keep their id
taken; `next_id` is unchanged.

#### Scenario: Fix a deleted project
- **WHEN** project 2's folder is gone and `cl9 global doctor --fix --yes` runs
- **THEN** entry 2 has `removed` set, a backup of the old index exists, and a new registration gets an id above every existing one

### Requirement: Fix exit codes and empty plans
`global doctor --fix --yes` SHALL exit 0 once every error is tombstoned (warnings do not count);
`--fix` without `--yes` exits like `global doctor`. `<ts>` uses the manifest backups' format. When
the plan is empty, `--yes` SHALL write nothing and make no backup.

#### Scenario: Second run is a no-op
- **WHEN** `global doctor --fix --yes` runs twice on the same stale entry
- **THEN** the second run exits 0, changes nothing and makes no backup

### Requirement: A returning folder is a new registration
Index lookups by uuid or path (`by_uuid`, `by_path`, and so `identity_state` and local `doctor`)
SHALL skip tombstoned entries; identity is still matched by uuid only. A folder whose entry is
tombstoned counts as unregistered, and `doctor --fix --yes` in it registers it with a new id.

#### Scenario: Folder comes back
- **WHEN** project 2 is tombstoned, its folder reappears and `cl9 doctor --fix --yes` runs in it
- **THEN** it is registered with a new id above every existing one, and entry 2 stays tombstoned

### Requirement: Tombstoned entries are not projects
Tombstoned entries SHALL be ignored by `broadcast` selection, by parent/child resolution and by
`doctor`'s name-clash check. `cl9 list` SHALL show them only with `--all`, marked `removed`. Selecting a
tombstoned id explicitly SHALL fail like an unknown id.

#### Scenario: Broadcast skips removed
- **WHEN** entry 2 is tombstoned and `cl9 broadcast info` runs
- **THEN** project 2 is neither run nor listed as skipped

#### Scenario: Selecting a removed id
- **WHEN** entry 2 is tombstoned and `cl9 broadcast 2 info` runs
- **THEN** it fails with the unknown-id message and runs nothing

#### Scenario: Listed as removed
- **WHEN** `cl9 list --all` runs with a tombstoned entry
- **THEN** that entry is shown with its id, path and `removed`
