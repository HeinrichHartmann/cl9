## ADDED Requirements

### Requirement: Status hook writes one file per session
The packaged hook SHALL read the hook JSON on stdin, take `session_id` and `hook_event_name`, map
the event to a state (`SessionStart` → started, `UserPromptSubmit` → working, `Stop` → idle,
`Notification` → blocked, `SessionEnd` → ended) and write
`.cl9/sessions/<session-id>.status` (relative to the project root it is installed in) with one line
`<state> <event> <iso-time> <pid>`, via temp file and rename. It SHALL write nothing when the state
is unchanged and MUST NOT need Python, jq or cl9.

#### Scenario: A turn
- **WHEN** the fake Claude runs one prompt in a project with the hook installed
- **THEN** the session's status file ends as `idle Stop …`, having been `working` during the turn

#### Scenario: Unknown event
- **WHEN** the hook receives an event not in the map
- **THEN** it exits 0 and writes nothing

### Requirement: init and doctor install and register the hook
`init` and `doctor --fix` SHALL install `.cl9/hooks/status.sh` (identical to the packaged copy) and
add cl9's entries for the five events to `.claude/settings.local.json`, creating it if missing and
keeping every other entry. `doctor` SHALL warn when the script is missing or differs, or an entry
is missing.

#### Scenario: Existing settings kept
- **WHEN** `settings.local.json` already has a permission rule and another hook
- **THEN** after `doctor --fix --yes` both are still there next to cl9's entries

#### Scenario: Outdated script
- **WHEN** `.cl9/hooks/status.sh` differs from the packaged copy
- **THEN** `doctor` warns and `doctor --fix --yes` replaces it

### Requirement: info shows the master state
`cl9 info` SHALL show the state of the session named in `[master] session` from its status file,
or `-` when there is no session or no file. `--json` SHALL include
`master: {session, state, since}` (nulls when unknown).

#### Scenario: Idle master
- **WHEN** the master session's status file says `idle Stop 2026-12-24T10:00:00Z 123`
- **THEN** `cl9 info --json` reports `master.state = "idle"` and `since` from the file
