# global-doctor Specification

## Purpose

Health of the project index (stale entries: missing folder or manifest, uuid mismatch) and their removal (ADR 0005 §7), and
the one-time conversion of a machine from project numbers to uuids (ADR 0026 §3).

## Requirements

### Requirement: Index health checks
`cl9 global doctor` SHALL check each index entry, reading manifests and the schedule but running nothing in projects: error
when the folder is missing, when it has no manifest, or when the manifest's uuid differs from the entry's; warn when two
entries' manifests share a name, and for each entry of `cron.toml` that does not run. It SHALL exit 1 when any error is
found, 0 otherwise.

#### Scenario: Deleted folder
- **WHEN** a registered project's folder has been deleted
- **THEN** `cl9 global doctor` reports an error naming its short uuid and path and exits 1

#### Scenario: Healthy index
- **WHEN** every entry's folder has a manifest with the entry's uuid and names are unique
- **THEN** it reports no findings and exits 0

### Requirement: Stale entries are removed
`cl9 global doctor --fix` SHALL print the plan (one removal per erroring entry) and remove none of them; with `--yes` it
SHALL copy the index to `$CL9_HOME/backups/<ts>/index.toml` and then delete those entries. `--fix --yes` SHALL exit 0 once
every error is removed (warnings do not count). When the plan is empty, `--yes` SHALL write nothing and make no backup.

#### Scenario: A deleted project
- **WHEN** a project's folder is gone and `cl9 global doctor --fix --yes` runs
- **THEN** its entry is gone from the index, a backup of the old index exists, and `broadcast` and `list` do not know it

#### Scenario: Folder comes back
- **WHEN** the folder reappears and `cl9 doctor --fix` runs in it
- **THEN** it is registered again, with the uuid of its manifest

### Requirement: Converting a machine
On an index or records with project numbers, `cl9 global doctor` SHALL report an error, and `--fix` SHALL (without `--yes`):
refuse while cl9d runs; copy the index and cl9d's records to a new folder below `$CL9_HOME/backups/`; convert the records to
uuids with the ids in the index, also of removed entries; then rewrite the index without ids and removed entries; and print
which uuid each number was. It SHALL be repeatable, also after it was interrupted anywhere. A number that is not in the index
SHALL be reported and its records left out. When the records have numbers and the
index has none at all (missing, or without them), `--fix` SHALL change nothing, say to restore the index, and exit 1. No prompt that was sent, or may have been, SHALL be sent again, and none that
waits for a project in the index SHALL be lost. Records that cannot be read SHALL be left as they are, with the index.

#### Scenario: Waiting and sent prompts
- **WHEN** records have one prompt waiting and one sent, and the machine is converted
- **THEN** the waiting one is sent once when its agent is ready, and the sent one is not sent again

#### Scenario: Interrupted
- **WHEN** the conversion dies after writing the records and before writing the index, and runs again
- **THEN** it completes

#### Scenario: Daemon running
- **WHEN** cl9d runs
- **THEN** `--fix` changes nothing and says to stop it
