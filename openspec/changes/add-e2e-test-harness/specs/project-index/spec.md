# Spec Delta

## Purpose

The index of known projects: which folders are cl9 projects and their ids. It is the only source
cl9 uses for "all projects" and for relations between projects.

## ADDED Requirements

### Requirement: Init registers the project
`cl9 init` (and `cl9 doctor --fix` for a manifest without registration) SHALL register the project
in `$CL9_HOME/index.toml` with its resolved absolute path (symlinks resolved) and the next free id.
Registering again, by any spelling of the path, SHALL keep its id.

#### Scenario: First registrations
- **WHEN** three projects are created with `cl9 init` in a fresh `CL9_HOME`
- **THEN** the index lists them with ids 1, 2 and 3 in creation order

#### Scenario: Registering again
- **WHEN** `cl9 doctor --fix` runs on a registered project
- **THEN** its id is unchanged and no new entry is added

#### Scenario: Via a symlinked path
- **WHEN** a registered project is reached through a symlink to its folder (e.g. `/var/...` vs `/private/var/...`) and `cl9 doctor --fix` runs
- **THEN** its id is unchanged and no new entry is added

### Requirement: Init creates what is missing and changes nothing that exists
`cl9 init` SHALL create, from templates, only what is missing (`.cl9/` with manifest and generated
`.cl9/AGENTS.md`, wiki skeleton, beads tracker, `AGENTS.md`, `CLAUDE.md` link, `.gitignore`) and
register the project. It MUST NOT modify, replace or remove any existing file, wiki page or
tracker, except the supported mutations: appending `.cl9/` to an existing `.gitignore`, and adding
the cl9 pointer section to an existing `AGENTS.md` (and `CLAUDE.md` when it is a separate file).

#### Scenario: Existing content is left alone
- **WHEN** `cl9 init` runs in a folder that already has a wiki, a beads tracker, an `AGENTS.md` and a `.gitignore`
- **THEN** the wiki and tracker are byte-identical afterwards, `.gitignore` and `AGENTS.md` differ only by the appended `.cl9/` line and the added pointer section, and the project is registered

#### Scenario: Supported mutations are idempotent
- **WHEN** `.gitignore` already ignores `.cl9/` and `AGENTS.md` already has the pointer section
- **THEN** `cl9 init` leaves both byte-identical

#### Scenario: Missing pieces are created
- **WHEN** `cl9 init` runs in an empty folder
- **THEN** the manifest, `.cl9/AGENTS.md`, wiki skeleton, beads tracker, `AGENTS.md` with the pointer line, `CLAUDE.md` link and a `.gitignore` ignoring `.cl9/` exist, and the project is registered

### Requirement: Init refuses on an initialised project
`cl9 init` SHALL refuse, without changing anything, when the folder already has a cl9 manifest,
and point to `cl9 doctor --fix`.

#### Scenario: Second init
- **WHEN** `cl9 init` runs on a folder that has `.cl9/project.toml`
- **THEN** it exits with an error naming `cl9 doctor --fix` and no file changes

### Requirement: Doctor registers unregistered projects
`cl9 doctor` SHALL report a project whose manifest exists but which is not in the index, and
`cl9 doctor --fix` SHALL register it, keeping all other behaviour of `--fix`.

#### Scenario: Manifest without registration
- **WHEN** a folder has a manifest but no index entry and `cl9 doctor --fix --yes` runs
- **THEN** the project is registered with the next free id

### Requirement: Moved projects are reported
When a project's folder no longer exists at its registered path, or a project's manifest is found
at a path other than its registered one, `cl9 doctor` SHALL report the mismatch and MUST NOT change
the index on its own.

#### Scenario: Folder moved
- **WHEN** a registered project folder is moved and `cl9 doctor` runs in its new location
- **THEN** doctor reports that the project is registered under its old path

### Requirement: Ids are low integers and never reused
Project ids SHALL be positive integers assigned in registration order, only ever increasing. An id
once assigned MUST NOT be given to another project, also after its project was removed. (This
change adds no removal command; removal is the later `cl9 global` maintenance.)

#### Scenario: Removed project keeps its id taken
- **WHEN** project 2's entry is removed from the index (by hand, as tests do) and a new project is registered
- **THEN** the new project gets id 4, not 2

### Requirement: The index is the only source of projects
Wherever cl9 needs all projects or a project's children (listing, `doctor`, the generated
`.cl9/AGENTS.md`), it SHALL read the index and the registered projects' manifests, and MUST NOT scan
folders. A project's children are the registered projects whose manifest names it as `parent`.

#### Scenario: Children from anywhere
- **WHEN** a child project in an unrelated folder names a registered project as its parent
- **THEN** the parent's `.cl9/AGENTS.md`, after `cl9 doctor --fix` in the parent, lists the child

#### Scenario: A child does not edit its parent
- **WHEN** a new child project is created with `cl9 init`
- **THEN** no file in the parent's folder changes; the parent's `.cl9/AGENTS.md` is updated on the parent's next `cl9 doctor --fix`, and until then `cl9 doctor` in the parent reports it as outdated

#### Scenario: Unregistered folders are invisible
- **WHEN** a folder has a manifest but is not in the index
- **THEN** it does not appear as a project or child, and `cl9 doctor` in that folder reports it as not registered

### Requirement: Index writes are atomic
cl9 SHALL write the index by writing a temporary file in the same directory and renaming it, so a
reader never sees a partial index.

#### Scenario: Concurrent registration
- **WHEN** two `cl9 init` processes register different projects at the same time
- **THEN** both projects are in the index afterwards with different ids
