# project-index Specification

## Purpose

The index of known projects and how a project is identified and selected: identity (uuid), label (name)
and location (path) (ADR 0026). The index is the only source cl9 uses for "all projects" and for
relations between projects.

## Requirements

### Requirement: A project has a uuid and a name, and no number
Each project SHALL have a `uuid` (identity, generated once, never changed), a `name` (a label, the owner's to change) and a
`path` (its location, stored resolved in the index). The manifest SHALL record `uuid` and `name` and no `id`. The index SHALL
be a set of entries with `uuid`, `path` and time of registration; its order means nothing, and a project that is removed
SHALL be deleted from it.

#### Scenario: Fields after init
- **WHEN** a project is created with `cl9 init`
- **THEN** its manifest has a `uuid` and no `id`, and the index has an entry with the same `uuid` and the resolved path

### Requirement: Saying which project
Wherever a command takes a project, it SHALL take its name or the beginning of its uuid (at least 4 characters), upper and
lower case not mattering. A whole uuid SHALL always win. Else it must fit exactly one project; if it fits none or several,
cl9 SHALL say what fits and do nothing. An empty text SHALL be an error. Lists SHALL show 4 characters of the uuid, more where 4 do not say which project is
meant; `--json` SHALL have the whole uuid.

#### Scenario: A shared name
- **WHEN** two projects are named `twin` and `cl9 task create X --to twin` runs
- **THEN** both are listed with their short uuids and nothing is created

#### Scenario: A name that is another's uuid prefix
- **WHEN** one project is named `77c2` and another's uuid begins with `77c2`
- **THEN** `77c2` is ambiguous and nothing is done

#### Scenario: Numbers
- **WHEN** `--to 1` is given and no project is named `1`
- **THEN** it fails: there is no such project

### Requirement: An index with numbers is read and not written
An index of an earlier standard SHALL be read, ignoring ids, with removed entries absent. No command SHALL write it, so that
the ids which cl9d's records need stay until `cl9 global doctor --fix` has converted the records (`global-doctor`). `cl9 init`
SHALL refuse before writing anything; `cl9 doctor --fix` SHALL do the rest and say that the project is not registered.

#### Scenario: Doctor before the conversion
- **WHEN** `cl9 doctor --fix` runs in an unregistered project while the index still has numbers
- **THEN** the index is byte-identical afterwards and the output names `cl9 global doctor --fix`

### Requirement: Init creates what is missing and changes nothing that exists
`cl9 init` SHALL create, from templates, only what is missing (`.cl9/` with manifest and generated
`.cl9/AGENTS.md`, wiki skeleton, beads tracker, `AGENTS.md`, `CLAUDE.md` link, `.gitignore`) and
register the project. It MUST NOT modify, replace or remove any existing file, wiki page or
tracker, apart from the supported mutations below.

#### Scenario: Existing content is left alone
- **WHEN** `cl9 init` runs in a folder that already has a wiki, a beads tracker, an `AGENTS.md` and a `.gitignore`
- **THEN** the wiki and tracker are byte-identical afterwards, `.gitignore` and `AGENTS.md` differ only by the appended `.cl9/` line and the added pointer section, and the project is registered

### Requirement: Init's supported mutations
The only changes `cl9 init` SHALL make to existing files are: appending `.cl9/` to `.gitignore`, and
adding the cl9 pointer section to `AGENTS.md` (and `CLAUDE.md` when it is a separate file), and moving a
`CLAUDE.md` that is the only brief to `AGENTS.md`, with a link in its place. All SHALL be idempotent.

#### Scenario: Supported mutations are idempotent
- **WHEN** `.gitignore` already ignores `.cl9/` and `AGENTS.md` already has the pointer section
- **THEN** `cl9 init` leaves both byte-identical

#### Scenario: Missing pieces are created
- **WHEN** `cl9 init` runs in an empty git repo
- **THEN** the manifest, `.cl9/AGENTS.md`, wiki skeleton, beads tracker, `AGENTS.md` with the pointer line, `CLAUDE.md` link and a `.gitignore` ignoring `.cl9/` exist, the project is registered, and the only new commit, if any, is the one `bd init` makes

### Requirement: Providers are chosen per project, none included
`cl9 init` SHALL accept `--tasks` (`beads`, `todoist`, `linear` or `none`, default `beads`) and
`--screen-manager` (`herdr`, `tmux` or `none`, default `herdr`) and record them in the manifest.
When a provider is `none`, cl9 SHALL neither set it up nor report differences about it.

#### Scenario: No tasks provider
- **WHEN** `cl9 init --tasks none` runs with `bd` on PATH
- **THEN** no `bd` command runs, the manifest records `provider = "none"`, and `cl9 doctor` reports nothing about a tracker

### Requirement: Tools keep their own behaviour
cl9 SHALL follow the policies of the tools it runs and MUST NOT prevent or undo their effects; for
example `bd init` commits its own config, and cl9 leaves that commit in place.

#### Scenario: bd's commit stays
- **WHEN** `cl9 init` runs `bd init` in a git repo
- **THEN** bd's commit is in the history afterwards and cl9 made no commit of its own

### Requirement: Init refuses on an initialised project
`cl9 init` SHALL refuse, without changing anything, when the folder already has a cl9 manifest, and
point to `cl9 doctor --fix`.

#### Scenario: Second init
- **WHEN** `cl9 init` runs on a folder that has `cl9.toml`
- **THEN** it exits with an error naming `cl9 doctor --fix` and no file changes

### Requirement: Nested projects are not supported
`cl9 init` SHALL refuse, without writing anything, when a folder above or below the one given is a cl9 project (it has
`cl9.toml`). Below, registered projects count, and `init` and `cl9 doctor --fix` also look down the tree, but not into
folders that can be built or fetched again (dependency and cache folders), that git ignores, that are other checkouts of the
repository or that are on another device. `cl9 doctor` SHALL report such a project as an error (without `--fix`: a
registered one, or one above), and `cl9 doctor --fix` SHALL change nothing of it.

A git worktree (its `.git` is a file that points into a repository's `.git/worktrees/`) is not a cl9 project, although it
has the committed `cl9.toml`: a command run in it acts on the project around it, it does not count as nested, and `init`
refuses it. A submodule is not a worktree.

#### Scenario: Init around a project
- **WHEN** `cl9 init` runs on a folder that has a cl9 project below it
- **THEN** it fails with "nested cl9 projects are not supported", naming the inner project, and no file changes

#### Scenario: A command in a worktree
- **WHEN** a command runs in a git worktree inside a project
- **THEN** it acts on that project, and `cl9 doctor` there reports no nesting

#### Scenario: Init inside a project
- **WHEN** `cl9 init` runs in a folder of a cl9 project
- **THEN** it fails with "nested cl9 projects are not supported", naming that project, and no file changes

### Requirement: Doctor resolves registration by identity
`cl9 doctor` SHALL compare the manifest's `uuid` with the index and report: not registered (unknown
or missing uuid), moved (known uuid, registered path gone), or copied (known uuid, registered path
still holds that uuid). `cl9 doctor --fix` SHALL register an unregistered project (assigning a uuid
if missing) and update the path of a moved one; a copy is only reported.

#### Scenario: Manifest without registration
- **WHEN** a folder has a manifest unknown to the index and `cl9 doctor --fix` runs
- **THEN** the project is registered and keeps (or gets) a uuid

#### Scenario: Folder moved
- **WHEN** a registered project folder is moved and `cl9 doctor --fix` runs in its new location
- **THEN** the index entry keeps its uuid and now has the new path; no second entry is created

#### Scenario: Folder copied
- **WHEN** a registered project folder is copied and `cl9 doctor` runs in the copy
- **THEN** doctor reports the copy as a duplicate identity, and `--fix` changes nothing for it

#### Scenario: Via a symlinked path
- **WHEN** a registered project is reached through a symlink to its folder (e.g. `/var/...` vs `/private/var/...`) and `cl9 doctor --fix` runs
- **THEN** it is recognised as the same project; no entry or path changes

### Requirement: Names are labels and may clash
Names SHALL NOT identify a project. When two registered projects share a name, `cl9 doctor` SHALL
warn in both.

#### Scenario: Duplicate name
- **WHEN** two registered projects have the same name
- **THEN** `cl9 doctor` warns about the clash in each, and both keep working

### Requirement: Parent links use the uuid, with the name for humans
A manifest MAY set `parent` (a name); `.cl9/state.json` MAY record `parent_uuid`. When `parent_uuid` is recorded it SHALL decide;
otherwise the name SHALL be resolved through the index; when several projects have it, none SHALL be chosen and `doctor`
SHALL warn. `cl9 doctor --fix` SHALL record `parent_uuid` when the name resolves unambiguously.

#### Scenario: Parent set by name
- **WHEN** a child's manifest has `parent = "Boss"` only and `cl9 doctor --fix` runs
- **THEN** `state.json` has Boss's `parent_uuid`

#### Scenario: Parent renamed
- **WHEN** the parent project is renamed after the child's `parent_uuid` was recorded
- **THEN** the child still resolves to the same parent

### Requirement: The index is the only source of projects
Wherever cl9 needs all projects or a project's children (listing, `doctor`, the generated
`.cl9/AGENTS.md`), it SHALL read the index and the registered projects' manifests, and MUST NOT scan
folders. A project's children are the registered projects whose parent link resolves to it.

#### Scenario: Children from anywhere
- **WHEN** a child project in an unrelated folder links to a registered project as its parent
- **THEN** the parent's `.cl9/AGENTS.md`, after `cl9 doctor --fix` in the parent, lists the child

#### Scenario: A child does not edit its parent
- **WHEN** a new child project is created with `cl9 init`
- **THEN** no file in the parent's folder changes; the parent's `.cl9/AGENTS.md` is updated on the parent's next `cl9 doctor --fix`, and until then `cl9 doctor` in the parent reports it as outdated

#### Scenario: Unregistered folders are invisible
- **WHEN** a folder has a manifest but is not in the index
- **THEN** it does not appear as a project or child elsewhere, and `cl9 doctor` in that folder reports it as not registered

### Requirement: Upgrades within v2 run as migrations
`cl9 doctor --fix` SHALL run pending migrations for projects on an older v2 standard before other
repairs, all of them in one go: standard 1 → 2 assigns a uuid and fills in `parent_uuid` where the parent name resolves,
4 → 5 removes `id` from the manifest, 5 → 6 moves it to `cl9.toml`; the repairs that follow register the project. Projects from cl9 v1 are not supported.

#### Scenario: Standard 1 project upgraded
- **WHEN** a project with a standard-1 manifest (no uuid) is repaired with `cl9 doctor --fix`
- **THEN** its manifest is on the current standard with a uuid and no id, it is registered, and its own content is unchanged

#### Scenario: Normal commands refuse an old standard
- **WHEN** a command that acts on one project, other than `doctor`, runs on a standard-1 project
- **THEN** it refuses and points to `cl9 doctor --fix`

#### Scenario: Listing shows old projects
- **WHEN** `cl9 broadcast info` runs and a registered project is on standard 1
- **THEN** it is reported as skipped with "needs `cl9 doctor --fix`"; the others are listed
