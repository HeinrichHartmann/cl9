# session-status Specification

## Purpose

Live state of Claude sessions per project via a packaged shell hook writing `.cl9/sessions/*.status`, its installation, and the master state in `cl9 info` (ADR 0006).

## Requirements

### Requirement: init and doctor install and register the hook
`init` and `doctor --fix` SHALL install `.cl9/hooks/status.sh` (identical to the packaged copy; run
through `sh`, so no executable bit is needed), ensure `.claude/settings.local.json` is listed in
`.gitignore`, and add cl9's entry for each of its seven events to `.claude/settings.local.json`,
creating it if missing and keeping every other entry. `doctor` SHALL warn when the script is missing or
differs, an entry is missing or points elsewhere, or the gitignore line is missing.

#### Scenario: Existing settings kept
- **WHEN** `settings.local.json` already has a permission rule and another hook
- **THEN** after `doctor --fix` both are still there next to cl9's entries

#### Scenario: Moved project
- **WHEN** a project with registered hooks is moved and `doctor --fix` runs
- **THEN** each event has exactly one cl9 entry, pointing at the new root

#### Scenario: Outdated script
- **WHEN** `.cl9/hooks/status.sh` differs from the packaged copy
- **THEN** `doctor` warns and `doctor --fix` replaces it

### Requirement: Settings entry format
Each cl9 entry SHALL have exactly this shape, written 2-space indented with one key per line (the
fake Claude parses it):
`{"hooks": {"<Event>": [{"hooks": [{"type": "command", "command": "exec sh \"<root>/.cl9/hooks/status.sh\""}]}]}}`.
cl9's entries are recognised by a command ending in `.cl9/hooks/status.sh"`; an entry with a wrong
root or without `exec` is replaced, never duplicated. A malformed settings file is never overwritten: `doctor --fix`
and `init` fail at that step and leave the file as it is.

#### Scenario: Master on Linux
- **WHEN** Claude runs the hook through dash
- **THEN** `master.pid` names Claude's own pid and `cl9 send` reaches the session

#### Scenario: Malformed settings
- **WHEN** `.claude/settings.local.json` is not valid JSON
- **THEN** `doctor --fix` reports it and stops without changing the file

### Requirement: info shows the master state
`cl9 info` SHALL append `master <state>`: the state from `.cl9/master.pid` when the master is
running, `master stopped` when a session is recorded but not running, `master -` when the manifest
has no session. `--json` SHALL include `master: {session, state, since, pid, terminal}` (nulls when
unknown).

#### Scenario: Idle master
- **WHEN** the master is running and `master.pid` has `state=idle`, `pid=123`, `terminal=tmux:%1`
- **THEN** `cl9 info --json` reports `master.state = "idle"`, `pid = 123`, `terminal = "tmux:%1"`

#### Scenario: Dead master
- **WHEN** `master.pid` names a pid that is gone
- **THEN** `cl9 info` reports `master stopped`

### Requirement: The hook maintains master.pid
On every hook event (states as before) the hook SHALL read `agent.session` from
`.cl9/state.json` (line match). If it is not the event's `session_id`, it SHALL do nothing.
Otherwise it SHALL write `.cl9/master.pid` (temp file + rename) with lines
`session=`, `pid=` (`$PPID`), `started=` (that process's start time), `terminal=` (`tmux:$TMUX_PANE`, else `herdr:$HC_TERMINAL_ID`, else
`-`), `state=`, `since=` (UTC).
It SHALL be POSIX sh and always exit 0.

#### Scenario: Master started outside cl9
- **WHEN** the manifest names session S and the fake Claude is started by hand with session S in tmux pane `%3`
- **THEN** after its first event `master.pid` holds S, the fake's pid, `terminal=tmux:%3`

#### Scenario: A turn
- **WHEN** the master runs one prompt
- **THEN** `master.pid` ends with `state=idle`

#### Scenario: Blocked, then released
- **WHEN** the fake runs with `FAKE_CLAUDE_BLOCK=1` and a prompt is sent
- **THEN** `state=blocked`, and after the block is released `state=idle`

#### Scenario: Other session
- **WHEN** a session T other than S runs in the project
- **THEN** no file is written

#### Scenario: Stale file
- **WHEN** `master.pid` names a pid that no longer exists and session S has an event
- **THEN** it now holds S's current pid

### Requirement: Only a question to the user counts as blocked
For a `Notification` event the hook SHALL record `blocked` only when `notification_type` is
`permission_prompt` or `elicitation_dialog`. Any other type SHALL change nothing.

#### Scenario: Idle reminder
- **WHEN** the master finished its turn and Claude sends a `Notification` with `idle_prompt` a minute later
- **THEN** `master.pid` still says `state=idle` and `cl9 send` delivers

### Requirement: A second live master does not take over
When `master.pid` names a different process that is still the running master (next requirement), the
hook SHALL leave the file unchanged and, on `SessionStart`, print one line to stdout naming that pid
and terminal.

#### Scenario: Second instance
- **WHEN** session S runs as pid P and a second process resumes S
- **THEN** `master.pid` still names P and the second session is told it is a duplicate

### Requirement: One check for a running master
cl9 SHALL decide "master running, and where" only from `.cl9/master.pid`: running when its session
equals the manifest's, its state is not `ended`, its pid is alive and that process's start time
equals `started=`. When the pid is alive but its start time cannot be read, it counts as running.
Neither cl9 nor the hook runs `ps`, which is setuid on macOS and refused by a sandbox: cl9 asks the
kernel, and the hook asks cl9 (`cl9 _started PID`).
`start`, `send`, `info` and `cl9 ui` MUST use this one check; the hook applies the same rule.

#### Scenario: Pid reused
- **WHEN** the file's pid is alive but started at another time, e.g. another project's Claude after a reboot
- **THEN** the master is reported not running, and the real master's next event takes the file

#### Scenario: Session left inside a running Claude
- **WHEN** `master.pid` says `state=ended` and its pid is still alive (`/clear` moved on to a new session)
- **THEN** the master is reported not running and `send` refuses

#### Scenario: Process start time unreadable
- **WHEN** the hook cannot learn the start time of a process and the file names another live pid
- **THEN** the file is left unchanged

### Requirement: A turn that breaks off ends
`Stop`, `StopFailure` (an API error) and `Interrupt` SHALL each record `idle`. A `SessionStart` with source `compact` SHALL
change nothing, since it happens in the middle of a turn as well as between turns.

#### Scenario: Interrupted
- **WHEN** the owner interrupts the master's turn
- **THEN** `master.pid` says `state=idle`

#### Scenario: Rate limit
- **WHEN** a turn ends with an API error
- **THEN** `master.pid` says `state=idle`

#### Scenario: Compaction while working
- **WHEN** the master compacts its conversation during a turn
- **THEN** `master.pid` still says `state=working`
