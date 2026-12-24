## ADDED Requirements

### Requirement: Index health checks
`cl9 global doctor` SHALL check each live index entry without running anything in projects:
error when the folder is missing, when it has no manifest, or when the manifest's uuid differs from
the entry's; warn when two live entries' manifests share a name. It SHALL exit 1 when any error is
found, 0 otherwise.

#### Scenario: Deleted folder
- **WHEN** a registered project's folder has been deleted
- **THEN** `cl9 global doctor` reports an error naming its id and path and exits 1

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

### Requirement: Tombstoned entries are not projects
Tombstoned entries SHALL be ignored by `broadcast` selection, by parent/child resolution and by
`doctor`'s name-clash check. `cl9 global ls` SHALL still list them, marked `removed`. Selecting a
tombstoned id explicitly SHALL fail like an unknown id.

#### Scenario: Broadcast skips removed
- **WHEN** entry 2 is tombstoned and `cl9 broadcast info` runs
- **THEN** project 2 is neither run nor listed as skipped

#### Scenario: Listed as removed
- **WHEN** `cl9 global ls` runs with a tombstoned entry
- **THEN** that entry is shown with its id, path and `removed`
