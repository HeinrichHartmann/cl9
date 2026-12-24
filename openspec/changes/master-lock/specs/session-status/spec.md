## MODIFIED Requirements

### Requirement: Status hook writes one file per session
The packaged hook SHALL map `hook_event_name` to a state (`SessionStart` started,
`UserPromptSubmit` working, `Stop` idle, `Notification` blocked, `SessionEnd` ended) and write
`.cl9/sessions/<session_id>.status` with one line `<state> <event> <iso-time> <pid> <terminal>`:
`<pid>` is `$PPID`, `<terminal>` is `herdr:$HC_TERMINAL_ID`, else `tmux:$TMUX_PANE`, else `-`.
It MUST NOT need Python, jq or cl9.

#### Scenario: A turn
- **WHEN** the fake Claude runs one prompt in a project with the hook installed
- **THEN** the session's status file ends as `idle Stop …`

#### Scenario: Blocked, then released
- **WHEN** the fake runs with `FAKE_CLAUDE_BLOCK=1` and a prompt is sent
- **THEN** the status file says `blocked`, and after the block is released it says `idle`

#### Scenario: Terminal recorded
- **WHEN** the fake Claude runs in a tmux pane `%3` of the harness server
- **THEN** its status line ends with `tmux:%3`

#### Scenario: Unknown event
- **WHEN** the hook receives an event not in the map
- **THEN** it exits 0 and writes nothing

### Requirement: info shows the master state
`cl9 info` SHALL append `master <state>` to its line: the state from the master's status file when
the resolver reports it running, `master stopped` when a session is recorded but not running, and
`master -` when the manifest has no session. `--json` SHALL include
`master: {session, state, since, pid, terminal}` (nulls when unknown).

#### Scenario: Idle master
- **WHEN** the master is running and its status file says `idle Stop 2026-12-24T10:00:00Z 123 tmux:%1`
- **THEN** `cl9 info --json` reports `master.state = "idle"`, `pid = 123`, `terminal = "tmux:%1"`

#### Scenario: Dead master
- **WHEN** the lock names the master but its pid is gone
- **THEN** `cl9 info` reports `master stopped`

## ADDED Requirements

### Requirement: The hook writes the master lock
On every mapped event the hook SHALL read `[master] session` from `.cl9/project.toml`. When it is
empty or differs from the event's session id, the hook SHALL do no lock work. When it matches, the
hook SHALL write `.cl9/sessions/master.lock` (`session=`, `pid=`, `terminal=`, `since=` lines; temp
file + rename) unless the lock already names a different pid that is alive and runs `claude`. On
`SessionEnd` of the lock's own pid it SHALL remove the lock.

#### Scenario: Master started outside cl9
- **WHEN** the manifest names session S and the fake Claude is started by hand with session S
- **THEN** after its first event `master.lock` holds S, the fake's pid and its terminal

#### Scenario: Other session
- **WHEN** a session T ≠ S runs in the project
- **THEN** it writes only its status file and never touches `master.lock`

#### Scenario: No master configured
- **WHEN** the manifest has no `[master] session`
- **THEN** no session writes `master.lock`

#### Scenario: Stale lock taken over
- **WHEN** `master.lock` names a pid that no longer exists and session S has an event
- **THEN** the lock now holds S's current pid

### Requirement: A duplicate master is warned, never locked
When the lock is held by another live `claude` pid, the hook SHALL leave the lock unchanged, append
`dup` to its status line, and on `SessionStart` print one line to stdout naming the holder's pid
and terminal. `doctor` and `info` SHALL warn about a live duplicate.

#### Scenario: Second instance
- **WHEN** session S is running and holds the lock, and a second process resumes S
- **THEN** the lock still names the first pid, the second's status line ends in `dup`, and `cl9 doctor` warns

### Requirement: One resolver for the master
cl9 SHALL decide "master running, and where" only through one function: running when the manifest
has a session, `master.lock` names that session, and the lock's pid is alive with command name
`claude` (basename of the harness command; `CL9_CLAUDE` in tests). `start`, `send`, `info` and
`cl9 ui` MUST use it.

#### Scenario: Pid reused
- **WHEN** the lock's pid is alive but runs another program
- **THEN** the master is reported not running
