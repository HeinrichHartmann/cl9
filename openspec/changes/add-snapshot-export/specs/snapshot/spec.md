## ADDED Requirements

### Requirement: A snapshot carries the whole project
`cl9 snapshot create` SHALL store the project's folder (minus what `.resticignore` excludes), its tickets' export, its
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

### Requirement: `.resticignore` is the one list of what is left out
`cl9 snapshot create` SHALL pass the project's `.resticignore` to restic as `--exclude-file`, with `--exclude-caches`, and SHALL leave out
`.cl9/local`; git's folder stays whole. The manifest has no exclude list; `m0006` moves `[backup] exclude` there. cl9 writes no `CACHEDIR.TAG`.

#### Scenario: A branch called like a cache
- **WHEN** `.resticignore` excludes `dist` and git has a branch `dist`
- **THEN** the branch is in the snapshot

### Requirement: Every cache folder is decided about
A folder named `.venv`, `node_modules`, `__pycache__`, `.terraform`, `.cache`, `build` or `dist` is considered when `.resticignore` excludes
it or has a `!` line for it, whatever git says. `cl9 doctor` SHALL warn about the others and `--fix` SHALL add plain name lines, which count at
any depth, before the `!` lines, and never an absolute or `./` pattern. cl9 SHALL match patterns as restic does (a smoke test compares them). `cl9 snapshot create` SHALL stop on them before restic runs, naming `cl9 doctor --fix` and `!name`; `--force`
SHALL go on. `create` repairs nothing. The check is shared with export.

#### Scenario: Kept
- **WHEN** `.resticignore` has `!dist`
- **THEN** `dist` is in the snapshot and nothing is said about it

#### Scenario: Nested packages
- **WHEN** packages of one repository each have a `node_modules`
- **THEN** one line excludes them all

### Requirement: The run ends with figures
`cl9 snapshot create` SHALL end with the files new and changed, the bytes added, the total size and the cache folders left out.
