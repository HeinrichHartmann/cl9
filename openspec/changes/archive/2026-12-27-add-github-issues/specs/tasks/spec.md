## ADDED Requirements

### Requirement: Tasks can be the issues of the project's GitHub repository
With provider `github` the project's tasks SHALL be the issues of the GitHub repository that is its `origin`, without pull
requests. `cl9 init --storage github` SHALL use this provider when `--tasks` is not given. `cl9 doctor --fix` SHALL create the
labels `in_progress` and `P0` to `P4` when they are missing. cl9 MUST NOT change or delete existing issues.

#### Scenario: Fresh project
- **WHEN** `cl9 init --storage github` runs
- **THEN** the provider is `github`, the labels exist, `.cl9/AGENTS.md` says how to use the issues, and there is no `.beads/`

#### Scenario: No repository
- **WHEN** the project has no GitHub `origin`, or is a folder in another repository
- **THEN** `cl9 doctor` reports it and no other repository's issues are shown

#### Scenario: Issues switched off
- **WHEN** the repository has issues disabled
- **THEN** `cl9 doctor` reports it with the command that enables them

### Requirement: GitHub issues through gh only
cl9 SHALL use the `gh` CLI (`$CL9_GH` when set) with its login and store no token. When GitHub cannot be asked, `cl9 doctor`
SHALL say so and `--fix` SHALL change nothing there.

#### Scenario: Not logged in
- **WHEN** `gh` has no login and `cl9 doctor --fix` runs
- **THEN** nothing is created, and the reason is in what is left

### Requirement: GitHub issues in the UI
The UI SHALL show the open issues and those closed in the last 90 days: with the label `in_progress` as in progress, open ones
with an open blocker as blocked. The labels `P0` to `P4` SHALL be the priority, `P2` without one. It SHALL follow changes within
30 seconds while a browser is connected and serve comments only for issues of that repository.

#### Scenario: Blocker closed
- **WHEN** the only blocker of an open issue is closed
- **THEN** the issue is no longer in the blocked column

#### Scenario: GitHub unreachable
- **WHEN** a `gh` call fails
- **THEN** the last good list stays, or the reason is shown when there is none

### Requirement: A task can be left for another project
`cl9 task create TITLE [--to PROJECT]` SHALL add a task to this project or, with the id or name of an indexed project, to that
one, and print where it is. The text comes from `-d`, or from `-f FILE`, `-` being stdin. A task for another project SHALL name
the project that left it. It SHALL work for GitHub issues and beads; other providers SHALL refuse and name their own tool.
Nothing SHALL be sent to the other project's agent.

#### Scenario: For another project
- **WHEN** the agent of `alpha` runs `cl9 task create "Add an export" --to beta`
- **THEN** `beta` has the task, its text names `alpha`, and `alpha` has no new task

#### Scenario: Ambiguous or unknown
- **WHEN** no indexed project, or more than one, has that name
- **THEN** nothing is created, and with several their ids are named

#### Scenario: Broadcast
- **WHEN** `cl9 broadcast 1,4 task create "Update the licence"` is confirmed
- **THEN** both projects have the task, and `--to` is refused there

### Requirement: Publishing a task needs to be said
When the task would be an issue of a public repository, `cl9 task create` SHALL create nothing without `--public`. With it, the
issue SHALL NOT name the project that left it.

#### Scenario: Public repository
- **WHEN** `cl9 task create "Fix the link" --to site` runs and that repository is public
- **THEN** nothing is created and the message names `--public`

#### Scenario: Visibility unknown
- **WHEN** GitHub cannot say whether the repository is public
- **THEN** nothing is created
