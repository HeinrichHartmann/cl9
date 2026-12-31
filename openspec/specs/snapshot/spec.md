# snapshot Specification

## Purpose

Snapshots of a whole project with restic: what is in them, what is left out, restore in place (ADR 0031 §6).

## Requirements

### Requirement: A snapshot carries the whole project
`cl9 snapshot create` SHALL store the project's folder (minus what `.resticignore` excludes), its tickets' export, its
secrets, and the harness's files for its conversation and notes, with the harness's version, encrypted by restic.

#### Scenario: Restored elsewhere
- **WHEN** a snapshot is restored
- **THEN** the folder has the files, the secrets and the conversation's files in `.cl9/restored/`, and the output names the harness's version

#### Scenario: What the harness cannot give
- **WHEN** the harness's conversation cannot be taken, or its file is not there
- **THEN** the snapshot is taken without it and `create` says so

#### Scenario: Secrets come back closed
- **WHEN** a snapshot is restored
- **THEN** `secrets/` has mode 0700 and each file in it 0600

### Requirement: `.resticignore` is the one list of what is left out
`cl9 snapshot create` SHALL pass the project's `.resticignore` to restic as `--exclude-file`, with `--exclude-caches`, and SHALL leave out
`.cl9/local`; git's folder stays whole. The manifest has no exclude list; `m0006` moves `[backup] exclude` there as plain patterns, prints
each line and warns, naming the paths, where one now also matches deeper in the tree. cl9 writes no `CACHEDIR.TAG`. A folder of the
conversation that is itself a symbolic link SHALL not be copied, with a warning.

#### Scenario: A branch called like a cache
- **WHEN** `.resticignore` excludes `dist` and git has a branch `dist`
- **THEN** the branch is in the snapshot

### Requirement: Every cache folder is decided about
A folder named `.venv`, `node_modules`, `__pycache__`, `.terraform`, `.cache`, `build` or `dist` is considered when `.resticignore` excludes
it or has a `!` line for it, whatever git says. For a project whose snapshot provider is restic, `cl9 doctor` SHALL warn about the others and
`--fix` SHALL add `name/*` lines, which count at any depth and leave files of that name, before the `!` lines, and never an absolute or `./` pattern. cl9 SHALL match patterns as restic does (a smoke test compares them). `cl9 snapshot create` SHALL stop on them before restic runs, naming `cl9 doctor --fix` and `!name`; `--force`
SHALL go on. `create` repairs nothing. The check is shared with export.

#### Scenario: Kept
- **WHEN** `.resticignore` has `!dist`
- **THEN** `dist` is in the snapshot and nothing is said about it

#### Scenario: Nested packages
- **WHEN** packages of one repository each have a `node_modules`
- **THEN** one line excludes them all

### Requirement: The first snapshot needs a yes
The first `cl9 snapshot create` SHALL show the size and ask before it makes the repository; `--yes` SHALL answer. Without a terminal and
without `--yes` it SHALL stop, naming `--yes`.

#### Scenario: A script
- **WHEN** `cl9 snapshot create --yes` runs without a terminal and there is no repository
- **THEN** the size is shown and the snapshot is taken

### Requirement: The environment is inherited
restic SHALL inherit cl9's environment as it is. The project's `SNAPSHOT_*` secrets SHALL be supplied like any secret, without the
prefix; the rule is never to have both. When restic fails for want of a password, cl9 SHALL name `RESTIC_PASSWORD_COMMAND` and
`RESTIC_PASSWORD_FILE`. `doctor` SHALL NOT ask for secrets.

#### Scenario: The operator takes it
- **WHEN** the caller's environment has the password and bucket key and the project has no `SNAPSHOT_*` secret
- **THEN** restic gets the caller's

### Requirement: Restore replaces the project in place
`cl9 snapshot restore [ID]` SHALL unpack into `.<folder>.cl9-restoring` beside the project and then swap: the folder is renamed to
`.<folder>.cl9-before-<UTC time>` and kept, its path printed, and the unpacked one takes the project's path. Uuid and registry stay.
It SHALL refuse while the agent runs, from inside an isolation, for a folder of another user, and when what was unpacked is not this
project.

#### Scenario: The agent runs
- **WHEN** the agent is running
- **THEN** nothing is unpacked or renamed, and `cl9 agent stop` is named

### Requirement: The run ends with figures
`cl9 snapshot create` SHALL end with the files new and changed, the bytes added, the total size and the cache folders left out.

#### Scenario: A second snapshot
- **WHEN** `cl9 snapshot create` runs after a file was changed
- **THEN** the output says how many files are new and changed, the bytes added and the total size
