# storage Specification

## Purpose

Where a project's repository lives (local git, GitHub, or nowhere), how that is declared in the
manifest, and what cl9 does on GitHub on the project's behalf.

## Requirements

### Requirement: Storage is chosen per project
`cl9 init` SHALL accept `--storage` (`git`, `github` or `none`, default `git`) and record it as
`[storage] provider`. For `git` and `github` it SHALL create a git repository when the folder is in
none. For `none` cl9 SHALL create no repository and report nothing about a missing one.

#### Scenario: Default
- **WHEN** `cl9 init` runs in an empty folder without `--storage`
- **THEN** the folder is a local git repository and nothing was sent to GitHub

#### Scenario: None
- **WHEN** `cl9 init --storage none --tasks-provider none` runs
- **THEN** there is no git repository and `cl9 doctor` does not ask for one

### Requirement: A github project is on GitHub
For a project with provider `github` and no `origin`, `cl9 init` and `cl9 doctor --fix --yes` SHALL
create a GitHub repository named like the folder, as `origin`, and push the current branch if it has
commits. It SHALL be private unless the manifest says `public`. An `origin` whose repository is empty
SHALL be pushed to; cl9 MUST NOT push to one that has content.

#### Scenario: Fresh project
- **WHEN** `cl9 init --storage github` runs in a folder without a remote
- **THEN** a private repository exists, is `origin`, and has the project's commits

#### Scenario: Declared later
- **WHEN** a local project's provider is changed to `github` and `cl9 doctor --fix --yes` runs
- **THEN** the project is on GitHub as a private repository

#### Scenario: Name taken
- **WHEN** a repository of that name already exists on the account
- **THEN** cl9 reports the failure and connects nothing

### Requirement: Visibility and Pages are declared in the manifest
`[storage] visibility` (`private` or `public`) and `pages` (true or false) SHALL be applied by
`cl9 doctor --fix --yes`; `cl9 doctor` SHALL report a difference. `cl9 init --storage github` records
`private` and `false`. A setting that is not declared MUST be left as it is on GitHub. Pages SHALL be
set up for deployment by the project's own GitHub Actions workflow.

#### Scenario: Made public
- **WHEN** the manifest is changed to `visibility = "public"` and `cl9 doctor --fix --yes` runs
- **THEN** the repository is public, and the plan named the change before

#### Scenario: Nothing declared
- **WHEN** a public repository's project declares no visibility and `cl9 doctor --fix --yes` runs
- **THEN** the repository stays public

### Requirement: Existing projects keep what they have
The migration to standard 3 SHALL record the provider as found: `github` when `origin` is on GitHub,
`git` for another repository of its own, else `none`. It MUST NOT contact GitHub or declare visibility
or Pages.

#### Scenario: Local project
- **WHEN** a project without a remote is migrated
- **THEN** its provider is `git` and it is not uploaded

### Requirement: GitHub through gh only
cl9 SHALL use the `gh` CLI (`$CL9_GH` when set) with its login. When `gh` is missing or GitHub cannot
be read, cl9 SHALL say so and change nothing there.

#### Scenario: Offline
- **WHEN** GitHub cannot be reached and `cl9 doctor --fix --yes` runs
- **THEN** the GitHub step is skipped with the reason and the other repairs run
