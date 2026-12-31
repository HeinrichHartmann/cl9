## ADDED Requirements

### Requirement: A snapshot carries the whole project
`cl9 snapshot create` SHALL store the project's folder (minus what can be built again and `[snapshot] exclude`), its tickets' export, its
secrets, and the harness's files for its conversation and notes, with the harness's version, encrypted by restic.

#### Scenario: Restored elsewhere
- **WHEN** a snapshot is restored with `--from LOCATION/UUID --to DIR` on another machine
- **THEN** DIR has the folder, the secrets and the conversation's files, and the output names the harness's version

#### Scenario: What the harness cannot give
- **WHEN** the harness's conversation cannot be taken, or its file is not there
- **THEN** the snapshot is taken without it and `create` says so

#### Scenario: Secrets come back closed
- **WHEN** a snapshot is restored
- **THEN** `secrets/` has mode 0700 and each file in it 0600

### Requirement: `.resticignore` says what is left out
`cl9 snapshot create` SHALL pass the project's `.resticignore` to restic as `--exclude-file`, with `--exclude-caches`, and SHALL leave out
`.cl9/local` and `[snapshot] exclude`; git's folder stays whole. cl9 writes no `CACHEDIR.TAG`.

#### Scenario: A branch called like a cache
- **WHEN** `.resticignore` excludes `dist` and git has a branch `dist`
- **THEN** the branch is in the snapshot

### Requirement: Every cache folder is decided about
A folder named `.venv`, `node_modules`, `__pycache__`, `.terraform`, `.cache`, `build` or `dist` is considered when it is excluded or a
comment in `.resticignore` names it, whatever git says. `cl9 doctor` SHALL warn about the others and `--fix` SHALL append an exclude line for
each. `cl9 snapshot create` SHALL stop on them before restic runs; `--fix` SHALL append the lines and go on, `--force` SHALL go on without.
The check is shared with export.

#### Scenario: Kept with a comment
- **WHEN** `.resticignore` has `# dist: release builds, kept on purpose`
- **THEN** `dist` is in the snapshot and nothing is said about it

### Requirement: The run ends with figures
`cl9 snapshot create` SHALL end with the files new and changed, the bytes added, the total size and the cache folders left out.
