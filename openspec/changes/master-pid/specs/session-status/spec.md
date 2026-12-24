## REMOVED Requirements

### Requirement: Status hook writes one file per session
**Reason**: cl9 leaves non-master sessions alone; only the master's state is recorded, in `.cl9/master.pid`.
**Migration**: `doctor --fix` deletes leftover `.cl9/sessions/`.

### Requirement: Status writes are safe and minimal
**Reason**: replaced by "The hook maintains master.pid".
**Migration**: none.

## MODIFIED Requirements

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

## ADDED Requirements

### Requirement: The hook maintains master.pid
On every hook event (states as before: started, working, idle, blocked, ended) the hook SHALL read `[master] session` from
`.cl9/project.toml` (line match). If it is empty or differs from the event's `session_id`, the hook
SHALL do nothing. Otherwise it SHALL write `.cl9/master.pid` (temp file + rename) with lines
`session=`, `pid=` (`$PPID`), `terminal=` (`herdr:$HC_TERMINAL_ID`, else `tmux:$TMUX_PANE`, else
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

### Requirement: A second live master does not take over
When `master.pid` names a different pid that is alive and runs `claude`, the hook SHALL leave the
file unchanged and, on `SessionStart`, print one line to stdout naming that pid and terminal.

#### Scenario: Second instance
- **WHEN** session S runs as pid P and a second process resumes S
- **THEN** `master.pid` still names P and the second session is told it is a duplicate

### Requirement: One check for a running master
cl9 SHALL decide "master running, and where" only from `.cl9/master.pid`: running when its session
equals the manifest's and its pid is alive with command name `claude` (basename of the harness
command; `CL9_CLAUDE` in tests). `start`, `send`, `info` and `cl9 ui` MUST use this one check.

#### Scenario: Pid reused
- **WHEN** the file's pid is alive but runs another program
- **THEN** the master is reported not running
