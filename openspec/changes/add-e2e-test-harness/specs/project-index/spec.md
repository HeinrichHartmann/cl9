# Spec Delta

## Purpose

The index of known projects: which folders are cl9 projects and their ids. It is the only source
cl9 uses for "all projects" and for relations between projects.

## ADDED Requirements

### Requirement: Init registers the project
`cl9 init` SHALL register the project in `$CL9_HOME/index.toml` with its absolute path and the next
free id. Running `cl9 init` again on a registered project SHALL keep its id.

#### Scenario: First registrations
- **WHEN** three projects are created with `cl9 init` in a fresh `CL9_HOME`
- **THEN** the index lists them with ids 1, 2 and 3 in creation order

#### Scenario: Re-running init
- **WHEN** `cl9 init` runs again on a registered project
- **THEN** its id is unchanged and no new entry is added

### Requirement: Ids are low integers and never reused
Project ids SHALL be positive integers assigned in registration order, only ever increasing. An id
once assigned MUST NOT be given to another project, also after its project was removed.

#### Scenario: Removed project keeps its id taken
- **WHEN** project 2 is removed from the index and a new project is registered
- **THEN** the new project gets id 4, not 2

### Requirement: The index is the only source of projects
Wherever cl9 needs all projects or a project's children (listing, `doctor`, the generated
`.cl9/AGENTS.md`), it SHALL read the index and the registered projects' manifests, and MUST NOT scan
folders. A project's children are the registered projects whose manifest names it as `parent`.

#### Scenario: Children from anywhere
- **WHEN** a child project in an unrelated folder names a registered project as its parent
- **THEN** the parent's `.cl9/AGENTS.md`, after `cl9 doctor --fix`, lists the child

#### Scenario: Unregistered folders are invisible
- **WHEN** a folder has a manifest but is not in the index
- **THEN** it does not appear as a project or child, and `cl9 doctor` in that folder reports it as not registered

### Requirement: Index writes are atomic
cl9 SHALL write the index by writing a temporary file in the same directory and renaming it, so a
reader never sees a partial index.

#### Scenario: Concurrent registration
- **WHEN** two `cl9 init` processes register different projects at the same time
- **THEN** both projects are in the index afterwards with different ids
