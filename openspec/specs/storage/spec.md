# storage Specification

## Purpose

Where a project's repository lives (local git, GitHub, or nowhere), how that is declared in the
manifest, and what cl9 does on GitHub on the project's behalf.

## Requirements

### Requirement: Storage is chosen per project
`cl9 init` SHALL accept `--storage` (`git`, `github` or `none`, default `git`) and record it as
`[storage] provider`. For `git` and `github` the folder SHALL be a repository of its own: cl9 SHALL create one
when the folder has no `.git`, also inside another repository. A project never writes into a repository around it,
and one that is a subfolder sharing that repository is not supported. When the repository around tracks files in the folder,
`cl9 init` and `cl9 doctor --fix` SHALL refuse before writing anything, naming that repository and the ways out, and
`cl9 doctor` SHALL report it as an error. `none` is a plain folder: cl9 SHALL create no repository, report nothing about a missing one, and not
start `git` unless a repository is around the folder.

#### Scenario: Default
- **WHEN** `cl9 init` runs in an empty folder without `--storage`
- **THEN** the folder is a local git repository and nothing was sent to GitHub

#### Scenario: Inside another repository
- **WHEN** `cl9 init` runs in a folder of another project or repository
- **THEN** the folder is its own repository and nothing is committed to the one around it

#### Scenario: Files tracked by the surrounding repository
- **WHEN** `cl9 init` runs in a folder whose files the surrounding repository tracks
- **THEN** it fails, naming that repository, and writes nothing; with `--storage none` it succeeds

#### Scenario: None
- **WHEN** `cl9 init --storage none --tasks none` runs
- **THEN** there is no git repository and `cl9 doctor` does not ask for one

### Requirement: A github project is on GitHub
For a project with provider `github` and no `origin`, `cl9 init` and `cl9 doctor --fix` SHALL
create a GitHub repository named like the folder, as `origin`, and push the current branch if it has
commits. It SHALL be private unless the manifest says `public`. An `origin` whose repository is empty
SHALL be pushed to; cl9 MUST NOT push to one that has content.

#### Scenario: Fresh project
- **WHEN** `cl9 init --storage github` runs in a folder without a remote
- **THEN** a private repository exists, is `origin`, and has the project's commits

#### Scenario: Declared later
- **WHEN** a local project's provider is changed to `github` and `cl9 doctor --fix` runs
- **THEN** the project is on GitHub as a private repository

#### Scenario: Name taken
- **WHEN** a repository of that name already exists on the account
- **THEN** cl9 reports the failure and connects nothing

### Requirement: Visibility and Pages are declared in the manifest
`[storage] visibility` (`private` or `public`) and `pages` (true or false) SHALL be applied by
`cl9 doctor --fix`; `cl9 doctor` SHALL report a difference. `cl9 init --storage github` records
`private` and `false`. A setting that is not declared MUST be left as it is on GitHub.

#### Scenario: Made public
- **WHEN** the manifest is changed to `visibility = "public"` and `cl9 doctor --fix` runs
- **THEN** the repository is public, and `cl9 doctor` named the difference before

#### Scenario: Nothing declared
- **WHEN** a public repository's project declares no visibility and `cl9 doctor --fix` runs
- **THEN** the repository stays public

### Requirement: Pages are a managed website
For a `github` project with `pages = true`, `cl9 doctor --fix` SHALL create `site/index.html` when
missing, keep the workflow `.github/workflows/cl9-pages.yml` identical to the packaged one, and set Pages
to deploy from it. The workflow publishes `site/` as committed on each push to the default branch. cl9
MUST NOT change existing files in `site/`, commit, or push.

#### Scenario: From declared to live
- **WHEN** `pages = true` is declared, `cl9 doctor --fix` runs, and the created files are committed, pushed and deployed
- **THEN** `cl9 doctor` reports no difference for the website

#### Scenario: Turned off
- **WHEN** `pages` is changed to false and `cl9 doctor --fix` runs
- **THEN** the workflow is gone, Pages are off and `site/` is unchanged

#### Scenario: New cl9 with a new workflow
- **WHEN** the project's `cl9-pages.yml` differs from the packaged one
- **THEN** `cl9 doctor` reports it as outdated and `--fix` replaces it

#### Scenario: The project deploys Pages itself
- **WHEN** another workflow in the project deploys Pages and `pages = true` is declared
- **THEN** cl9 reports it and creates neither a site nor a workflow

### Requirement: A clean doctor means the site is live
For a managed website `cl9 doctor` SHALL report a missing or outdated workflow, uncommitted site files, a
site that was never deployed, and a last deploy that did not succeed.

#### Scenario: Failed deploy
- **WHEN** the last run of the workflow on the default branch failed
- **THEN** `cl9 doctor` warns with a link to the run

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
- **WHEN** GitHub cannot be reached and `cl9 doctor --fix` runs
- **THEN** nothing is changed there, the other repairs run, and the reason is in what is left
