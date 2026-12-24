## Why
cl9 finds the master by the terminal name `cl9 start` gave it, so masters started any other way are
invisible (`cl9 broadcast send` reached 1 of 17 running masters on 2026-12-24). cl9 is not the
authoritative way to launch Claude. cl9 needs one way to find the master, whoever started it, and
must never trust a dead process.

## What Changes
- The manifest's `[master] session` alone says who the master is. cl9 leaves all other sessions alone.
- The status hook only acts for the master: it writes `.cl9/master.pid` (session, pid, terminal,
  state, since) on every event. Other sessions: no-op. No master in the manifest: no-op.
- A second live instance of the master does not overwrite the file; it is told it is a duplicate.
- One running check: `master.pid`'s session is the manifest's and its pid is alive and is `claude`.
  `start`, `send`, `info` and the UI use only it.
- `start`: running → nothing; not running → resume; no session in the manifest → generate a uuid,
  record it once, launch `claude --session-id <uuid>`.
- `send` delivers to the terminal in `master.pid`.
- **BREAKING (internal)**: per-session `.cl9/sessions/*.status`, the `master` pointer, `CL9_MASTER`,
  the pointer→manifest sync and adapters' `running()` by name are removed.

## Capabilities
### New Capabilities
(none)
### Modified Capabilities
- `session-status`: hook writes only `.cl9/master.pid`; one running check; info.
- `start`: running check, fresh-session id; pointer removed.
- `messages`: send via `master.pid`.

## Impact
`status.sh`, start/adapters, send/msg, info, doctor (delete `.cl9/sessions/`), ui, fake Claude
(terminal id, `--session-id`), tests.
