## MODIFIED Requirements

### Requirement: A project has a uuid and a name, and no number
Each project SHALL have a `uuid` (identity, generated once, never changed), a `name` (a label, the owner's to change) and a
`path` (its location, stored resolved in the index). The manifest SHALL record `uuid` and `name` and no `id`. The index SHALL
be a set of entries with `uuid`, location and what was last observed of it; its order means nothing, and an entry SHALL be removed
only by `cl9 registry forget`.

#### Scenario: Fields after init
- **WHEN** a project is created with `cl9 init`
- **THEN** its manifest has a `uuid` and no `id`, and the index has an entry with the same `uuid` and the resolved path

### Requirement: Doctor resolves registration by identity
`cl9 doctor` SHALL compare the manifest's `uuid` with the index and report: not registered (unknown
or missing uuid), moved (known uuid, registered path gone), or copied (known uuid, registered path
still holds that uuid), and for the first two name `cl9 import .`. `cl9 doctor --fix` SHALL give a project without a uuid one, and
SHALL NOT add to the index or change a location in it.

#### Scenario: Manifest without registration
- **WHEN** a folder has a manifest unknown to the index and `cl9 doctor --fix` runs
- **THEN** the index is unchanged and the output names `cl9 import .`

#### Scenario: Folder moved
- **WHEN** a registered project folder is moved and `cl9 import .` runs in its new location
- **THEN** the project keeps its uuid and is registered at the new path

#### Scenario: Folder copied
- **WHEN** a registered project folder is copied and `cl9 doctor` runs in the copy
- **THEN** doctor reports the copy as a duplicate identity, and `--fix` registers nothing

#### Scenario: Via a symlinked path
- **WHEN** a registered project is reached through a symlink to its folder (e.g. `/var/...` vs `/private/var/...`) and `cl9 doctor --fix` runs
- **THEN** it is recognised as the same project; no entry or path changes

### Requirement: Upgrades within v2 run as migrations
`cl9 doctor --fix` SHALL run pending migrations for projects on an older v2 standard before other
repairs, all of them in one go: standard 1 → 2 assigns a uuid and fills in `parent_uuid` where the parent name resolves,
4 → 5 removes `id` from the manifest, 5 → 6 moves it to `cl9.toml`. Projects from cl9 v1 are not supported.

#### Scenario: Standard 1 project upgraded
- **WHEN** a project with a standard-1 manifest (no uuid) is repaired with `cl9 doctor --fix`
- **THEN** its manifest is on the current standard with a uuid and no id, and its own content is unchanged

#### Scenario: Normal commands refuse an old standard
- **WHEN** a command that acts on one project, other than `doctor`, runs on a standard-1 project
- **THEN** it refuses and points to `cl9 doctor --fix`

#### Scenario: Listing shows old projects
- **WHEN** `cl9 broadcast info` runs and a registered project is on standard 1
- **THEN** it is reported as skipped with "needs `cl9 doctor --fix`"; the others are listed
