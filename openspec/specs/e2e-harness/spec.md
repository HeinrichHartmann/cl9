# e2e-harness Specification

## Purpose

The contract for cl9's end-to-end test harness: tests run real cl9 commands against throw-away
portfolios, with a fake Claude in a private tmux server, never touching the owner's real state.

## Requirements

### Requirement: Tests are isolated from the owner's machine state
Every end-to-end test SHALL set `CL9_HOME` and `CL9_SKILL_HOME` to fresh temporary folders,
`CL9_CLAUDE` to the fake, `CL9_BIN` to the dev build, and remove inherited `TMUX`, `TMUX_PANE`,
`CLAUDE_*` and `HERDR_*` variables. It SHALL leave `HOME`, `PATH` and git configuration unchanged and MUST NOT write
application state under `HOME` (cl9's own paths, direnv's allow list, bd configuration); tool caches
(uv, Python, git) may be written as usual.

#### Scenario: cl9-owned real state untouched
- **WHEN** the end-to-end suite runs
- **THEN** the real `~/.cl9`, `~/.claude/skills/cl9` and `~/.agents/skills/cl9` are unchanged

#### Scenario: No external writes under HOME
- **WHEN** a test runs a tool that may keep state under `HOME` (direnv, bd)
- **THEN** it either uses that tool's own override pointing into the sandbox, or does not perform the writing step (the builder never runs `direnv allow`; bd's usage events under `~/.beads` are disabled with `DO_NOT_TRACK=1`)

#### Scenario: Sandbox overrides in every subprocess
- **WHEN** the harness starts any cl9 subprocess
- **THEN** its environment has sandbox values for `CL9_HOME`, `CL9_SKILL_HOME`, `CL9_CLAUDE` and `CL9_BIN`, and no `TMUX`, `TMUX_PANE`, `CLAUDE_*` or `HERDR_*` variable

### Requirement: Tests run the cl9 under test
End-to-end tests SHALL run the development build of cl9 from the working tree, never an installed
cl9, both when they call cl9 and when cl9 or the fake calls back into cl9.

#### Scenario: Dev build everywhere
- **WHEN** a test runs `cl9 --version` directly and through the fake's reply path
- **THEN** both report the working tree's version and resolve to the dev build's executable

### Requirement: Real Claude is never started
The harness SHALL point `CL9_CLAUDE` at the fake, which is recognisable by its path
(`.../fake-claude` in the process arguments; as a `sh` script its process name is `sh`). Tests identify their processes only through their own screen manager: the panes
of the private tmux server and their process trees. Tests MUST NOT inspect other processes on the
machine.

#### Scenario: Resume command builds the fake
- **WHEN** a project's resume command is built during a test
- **THEN** it starts with the fake's path (the change that adds `start` asserts the pane's process tree runs the fake, matched by its path)

### Requirement: Portfolio builder creates realistic projects
The harness SHALL provide a way to declare a portfolio (names, labels such as type, parent links,
optional bare upstream repo, optional `.envrc` that is never allowed) and create it in the sandbox
as real git repos, initialised with the real `cl9 init`. The old-project preset is written
directly in the standard-1 layout (it is not created by `cl9 init`) and left unregistered.

#### Scenario: Declared portfolio exists
- **WHEN** a test declares three projects, one with a parent and one with an upstream
- **THEN** the sandbox contains three git repos with cl9 manifests reflecting the declaration, and the one with an upstream can push to it

### Requirement: Playground and old-project fixtures
The harness SHALL offer a realistic "playground" project (several wiki pages, at least one with an
invalid header, loose files, and seeded beads issues, through the fake bd by default) and an "old"
project on an older v2 standard (a standard-1 manifest without uuid, the legacy fenced cl9
section in `AGENTS.md`).

#### Scenario: Playground is realistic
- **WHEN** the playground fixture is created
- **THEN** `cl9 doctor` reports the invalid wiki page and `bd list` (the sandbox's bd) in that project shows the seeded issues

#### Scenario: Old project needs upgrading
- **WHEN** the old-project fixture is created
- **THEN** `cl9 doctor` reports pending migrations, and `cl9 doctor --fix` migrates it to the current standard, registers it and removes the legacy section, without losing its own content

### Requirement: Fake Claude stands in for the harness
The harness SHALL provide a fast fake Claude executable, selected through `CL9_CLAUDE`. It SHALL accept `--resume <id>`
(keeping that session id) or start with a new session id, print a recognisable banner, read input
lines, and exit cleanly when terminated. Real Claude MUST NOT be started by the suite.

#### Scenario: Resume keeps the session id
- **WHEN** the fake is started with `--resume abc`
- **THEN** it reports session id `abc` in its banner and in its hook events

#### Scenario: Starts fast
- **WHEN** the fake is started
- **THEN** its banner appears within one second (asserted)

### Requirement: Fake Claude emits the hook events cl9 relies on
The fake SHALL find its hook commands where Claude does, in the project's
`.claude/settings.local.json` (the fixed shape cl9 writes, ADR 0006), and run them with
Claude-shaped JSON on stdin for `SessionStart`, `UserPromptSubmit`, `Stop`, `Notification` and
`SessionEnd`, in real-session order. Without registered hooks it SHALL skip them silently.

#### Scenario: One prompt, two state changes
- **WHEN** the fake receives one input line
- **THEN** it fires `UserPromptSubmit` then `Stop`, in that order

### Requirement: Fake Claude answers cl9 messages
When an input contains an instruction of the form "reply with `cl9-gate reply <id>`", the fake SHALL
run that command with a canned reply that names the project, then fire `Stop`.

#### Scenario: Message triggers the reply command
- **WHEN** the fake receives a message containing "reply with `cl9-gate reply m1`"
- **THEN** it runs `cl9-gate reply m1` with a canned reply naming the project on stdin (the change that adds `cl9 msg` checks the stored reply end to end)

### Requirement: Fake Claude can simulate stuck states
The fake SHALL support switches (environment variables) to simulate a slow turn, a folder-trust
prompt at start-up (fires `Notification`, ignores input until answered) and a permission block in
the middle of a turn.

#### Scenario: Trust prompt
- **WHEN** the fake starts with the trust-prompt switch on
- **THEN** it shows a trust question, fires `Notification`, and does not process prompts until it receives the answer

#### Scenario: Permission block
- **WHEN** the fake processes a prompt with the permission-block switch on
- **THEN** it fires `UserPromptSubmit` then `Notification`, and fires no `Stop` until the block is released

### Requirement: Private tmux server is the screen manager under test
End-to-end tests that need a screen manager SHALL use a private, headless tmux server with a unique
socket name per test, and SHALL kill it at the end of the test. Killing the server SHALL be the way
to simulate a machine restart.

#### Scenario: No interference with the owner's tmux
- **WHEN** a test starts and finishes its tmux server
- **THEN** the owner's default tmux server and its sessions are unaffected

### Requirement: Marked, selectable and fast
End-to-end tests SHALL carry the `e2e` marker, SHALL be skipped (not failed) when `tmux` (or, for
the `real_bd` test, `bd`) is missing. Files whose tests take long SHALL carry the `slow` marker.
`make test` SHALL run the tests without it and finish in about a minute; CI and `make test-all` SHALL
run all. Tests SHALL be independent of each other, so that several run at the same time.

#### Scenario: On a developer's machine and on CI
- **WHEN** `make test` runs
- **THEN** the `slow` tests are left out, except on CI (`CI` is set), where they run too

#### Scenario: Selecting e2e tests
- **WHEN** the suite is run with `-m e2e`
- **THEN** only end-to-end tests run

#### Scenario: Missing tool
- **WHEN** `tmux` is not installed
- **THEN** tests needing it are reported as skipped with the reason

### Requirement: One lifecycle story test
The harness SHALL include a lifecycle test that drives a portfolio through the stages available in
cl9 at the time, in order: create projects, check them, repair and upgrade them. Each later
federation change SHALL extend this story with its own stage (index, broadcast, start, messages,
status) instead of adding a separate harness.

#### Scenario: Story against today's commands
- **WHEN** the lifecycle test runs before any federation feature exists
- **THEN** it creates a portfolio including the playground and the old project (upgraded by `doctor --fix`), runs `cl9 doctor` on each, applies `cl9 doctor --fix` on each in two passes, all end up in the index, and the only remaining WARN or ERROR finding is the playground's invalid wiki page

### Requirement: Fake bd stands in for beads
The harness SHALL provide a fast fake `bd` executable (`tests/e2e/bin/fake-bd`, POSIX sh), selected
through `CL9_BD`, supporting `init` (creates `.beads/` and commits it, like real bd), `create <title>`
(with `--json` output) and `list`, storing issues inside the project.

#### Scenario: Fake bd is fast
- **WHEN** the playground is built with the fake bd
- **THEN** no real `bd` process runs and the playground test takes under one second

### Requirement: Real bd is checked on demand
One end-to-end test SHALL build the playground with the real `bd`. It SHALL carry the `real_bd`
marker, be excluded from the default runs and run with `make e2e-real`, and be skipped when `bd` is
missing.

#### Scenario: Default run skips real bd
- **WHEN** `make test` runs
- **THEN** the `real_bd` test is not selected and no real `bd` process starts
