# Spec Delta

## Purpose

The index of known projects: which folders are cl9 projects and their ids. It is the only source
cl9 uses for "all projects" and for relations between projects.

## ADDED Requirements

### Requirement: Init registers the project
`cl9 init` SHALL register the project in `$CL9_HOME/index.toml` with its resolved absolute path
(symlinks resolved) and the next free id. Running `cl9 init` again on a registered project, by any
spelling of its path, SHALL keep its id.

#### Scenario: First registrations
- **WHEN** three projects are created with `cl9 init` in a fresh `CL9_HOME`
- **THEN** the index lists them with ids 1, 2 and 3 in creation order

#### Scenario: Re-running init
- **WHEN** `cl9 init` runs again on a registered project
- **THEN** its id is unchanged and no new entry is added

#### Scenario: Init via a symlinked path
- **WHEN** a registered project is initialised again through a symlink to its folder (e.g. `/var/...` vs `/private/var/...`)
- **THEN** its id is unchanged and no new entry is added

### Requirement: Registration without other changes
`cl9 init --register-only` SHALL register an existing project (one with a manifest) in the index
and MUST NOT create, change or remove any other file, nor run external tools.

#### Scenario: Old project stays as it is
- **WHEN** `cl9 init --register-only` runs on a project in an outdated layout
- **THEN** the project is in the index and every file in its folder is unchanged

#### Scenario: No manifest
- **WHEN** `cl9 init --register-only` runs in a folder without a manifest
- **THEN** it fails with a message to run `cl9 init` with a type, and registers nothing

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
