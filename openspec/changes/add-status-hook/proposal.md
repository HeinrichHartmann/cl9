## Why
The federation needs each master session's live state (working / idle / blocked / ended) and its
current session id: for `cl9 info`, for `start` (is it running?), for `run`/`send` guards and for
messaging. ADR 0006 decided how: a small shell hook shipped with cl9 writing status files.

## What Changes
- cl9 ships `src/cl9/hooks/status.sh` (POSIX sh, no jq). `init` and `doctor --fix` install it as
  `.cl9/hooks/status.sh` and register it in `.claude/settings.local.json` for `SessionStart`,
  `UserPromptSubmit`, `Stop`, `Notification`, `SessionEnd`, leaving other entries untouched.
- The hook writes `.cl9/sessions/<session-id>.status`: one line `<state> <event> <iso-time> <pid>`,
  atomically, only when the state changes.
- `doctor` checks the script matches the packaged copy and is registered; `--fix` repairs.
- `cl9 info` shows the master session's state (from `[master] session`), or `-` when unknown;
  `--json` adds `master: {session, state, since}`.

Out of scope: updating `[master] session` when a fresh session starts (comes with `start`),
cleanup of ended status files, other harnesses, the `run`/`send` guard (with `send`).

## Capabilities
### New Capabilities
- `session-status`: hook script, its installation and registration, status file format, `info` state.

### Modified Capabilities
- none (the `info` addition is specified in `session-status`).

## Impact
New `src/cl9/hooks/status.sh`, new step in `steps.py` (install + settings merge), `doctor.py`
check, `cli.py` info. e2e uses the fake Claude, which already fires hooks from
`settings.local.json`.
