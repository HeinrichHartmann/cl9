# session-status Specification

## Purpose

Live state of Claude sessions per project via a packaged shell hook writing `.cl9/sessions/*.status`, its installation, and the master state in `cl9 info` (ADR 0006).

## Requirements

### Requirement: Status hook writes one file per session
The packaged hook SHALL read the hook JSON on stdin, take `session_id` and `hook_event_name`, map
the event to a state (`SessionStart` → started, `UserPromptSubmit` → working, `Stop` → idle,
`Notification` → blocked, `SessionEnd` → ended) and write
`.cl9/sessions/<session-id>.status` (relative to the project root it is installed in) with one line
`<state> <event> <iso-time> <pid>`, where `<pid>` is `$PPID` (the harness process) and `<iso-time>`
is UTC. It MUST NOT need Python, jq or cl9.

#### Scenario: A turn
- **WHEN** the fake Claude runs one prompt in a project with the hook installed
- **THEN** the session's status file ends as `idle Stop …`

#### Scenario: Blocked, then released
- **WHEN** the fake runs with `FAKE_CLAUDE_BLOCK=1` and a prompt is sent
- **THEN** the status file says `blocked`, and after the block is released it says `idle`

#### Scenario: Unknown event
- **WHEN** the hook receives an event not in the map
- **THEN** it exits 0 and writes nothing

### Requirement: Status writes are safe and minimal
The hook SHALL create `.cl9/sessions/` if missing, write a temp file in that directory and rename
it, write nothing when the state equals the first word of the existing file (a missing file is a
change), and exit 0 on any error so it never blocks the harness.

#### Scenario: Unchanged state
- **WHEN** two `Stop` events arrive in a row
- **THEN** the file is written once

### Requirement: init and doctor install and register the hook
`init` and `doctor --fix` SHALL install `.cl9/hooks/status.sh` (identical to the packaged copy; run
through `sh`, so no executable bit is needed), ensure `.claude/settings.local.json` is listed in
`.gitignore`, and add cl9's entry for each of the five events to `.claude/settings.local.json`,
creating it if missing and keeping every other entry. `doctor` SHALL warn when the script is missing or
differs, an entry is missing or points elsewhere, or the gitignore line is missing.

#### Scenario: Existing settings kept
- **WHEN** `settings.local.json` already has a permission rule and another hook
- **THEN** after `doctor --fix --yes` both are still there next to cl9's entries

#### Scenario: Moved project
- **WHEN** a project with registered hooks is moved and `doctor --fix --yes` runs
- **THEN** each event has exactly one cl9 entry, pointing at the new root

#### Scenario: Outdated script
- **WHEN** `.cl9/hooks/status.sh` differs from the packaged copy
- **THEN** `doctor` warns and `doctor --fix --yes` replaces it

### Requirement: Settings entry format
Each cl9 entry SHALL have exactly this shape, written 2-space indented with one key per line (the
fake Claude parses it):
`{"hooks": {"<Event>": [{"hooks": [{"type": "command", "command": "sh \"<root>/.cl9/hooks/status.sh\""}]}]}}`.
cl9's entries are recognised by a command ending in `.cl9/hooks/status.sh"`; an entry with a wrong
root is replaced, never duplicated. A malformed settings file is never overwritten: `doctor --fix
--yes` fails that repair and stops, `init` refuses.

#### Scenario: Malformed settings
- **WHEN** `.claude/settings.local.json` is not valid JSON
- **THEN** `doctor --fix --yes` reports it and stops without changing the file

### Requirement: info shows the master state
`cl9 info` SHALL append `master <state>` to its line, the state of the session named in
`[master] session` from its status file, or `master -` when there is no session or no file.
`--json` SHALL include `master: {session, state, since}` with `since` the file's iso-time (nulls
when unknown).

#### Scenario: Idle master
- **WHEN** the master session's status file says `idle Stop 2026-12-24T10:00:00Z 123`
- **THEN** `cl9 info --json` reports `master.state = "idle"` and `since` from the file
