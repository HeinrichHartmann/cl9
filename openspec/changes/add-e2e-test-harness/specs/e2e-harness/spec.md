# Spec Delta

## Purpose

The contract for cl9's end-to-end test harness: tests run real cl9 commands against throw-away
portfolios, with a fake Claude in a private tmux server, never touching the owner's real state.

## ADDED Requirements

### Requirement: Tests are isolated from the owner's machine state
Every end-to-end test SHALL set `CL9_HOME` and `CL9_SKILL_HOME` to fresh temporary folders,
`CL9_CLAUDE` to the fake, and remove inherited `TMUX`, `TMUX_PANE`, `CLAUDE_*` and `HERDR_*`
variables. It SHALL leave `HOME`, `PATH` and git configuration unchanged, and MUST NOT write the
owner's real `~/.cl9`, `~/.claude`, `~/.agents` or projects in the owner's real index.

#### Scenario: Real state untouched
- **WHEN** the end-to-end suite runs
- **THEN** no file under the real `~/.cl9`, `~/.claude` or `~/.agents` is created or changed

#### Scenario: Sandbox overrides in every subprocess
- **WHEN** the harness starts any cl9 subprocess
- **THEN** its environment has sandbox values for `CL9_HOME`, `CL9_SKILL_HOME` and `CL9_CLAUDE`, and no `TMUX`, `TMUX_PANE`, `CLAUDE_*` or `HERDR_*` variable

### Requirement: Real Claude is never started
The harness SHALL make cl9 start the fake through `CL9_CLAUDE`, and SHALL fail a test if any real
`claude` process is started during it.

#### Scenario: Master session uses the fake
- **WHEN** cl9 starts a master session during a test
- **THEN** the process running in the pane is the fake, not `claude`

### Requirement: Portfolio builder creates realistic projects
The harness SHALL provide a way to declare a portfolio (names, labels such as type, parent links,
optional bare upstream repo, optional `.envrc`) and create it in the sandbox as real git repos,
initialised with the real `cl9 init`.

#### Scenario: Declared portfolio exists
- **WHEN** a test declares three projects, one with a parent and one with an upstream
- **THEN** the sandbox contains three git repos with cl9 manifests reflecting the declaration, and the one with an upstream can push to it

### Requirement: Playground and old-project fixtures
The harness SHALL offer a realistic "playground" project (several wiki pages, at least one with an
invalid header, loose files, and real beads issues) and an "old" project in an outdated layout
(cl9 v1 leftovers in `.cl9/`, a legacy fenced cl9 section in `AGENTS.md`).

#### Scenario: Playground is realistic
- **WHEN** the playground fixture is created
- **THEN** `cl9 doctor` reports the invalid wiki page and `bd list` in that project shows the seeded issues

#### Scenario: Old project needs upgrading
- **WHEN** the old-project fixture is created
- **THEN** `cl9 doctor` reports it as not current and `cl9 doctor --fix --yes` brings it to a clean state without losing its own content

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
When an input contains an instruction of the form "reply with `cl9 msg reply <id>`", the fake SHALL
run that command with a canned reply that names the project, then fire `Stop`.

#### Scenario: Message triggers the reply command
- **WHEN** the fake receives a message containing "reply with `cl9 msg reply m1`"
- **THEN** it runs `cl9 msg reply m1` with a canned reply naming the project on stdin (the change that adds `cl9 msg` checks the stored reply end to end)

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
End-to-end tests SHALL carry the `e2e` marker, SHALL be skipped (not failed) when `tmux` or `bd` is
missing, and the whole test suite SHALL finish in under 30 seconds on the owner's machine.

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
- **THEN** it creates a portfolio including the playground and old project, registers all in the index, runs `cl9 doctor` on each, applies `cl9 doctor --fix --yes`, and the only remaining finding is the playground's invalid wiki page
