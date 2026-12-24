## Why
cl9 finds the master session by the screen-manager terminal name that `cl9 start` gave it. Masters
started any other way (the owner's own launch, the old `spaces.toml` panes) are invisible:
`cl9 broadcast send` reached 1 of 17 running masters on 2026-12-24. cl9 is not the authoritative
way to launch Claude; a project is still a cl9 project however its master was started. cl9 needs
one way to find the master, independent of who started it, and must never be fooled by a dead
process (no tombstones).

## What Changes
- The manifest's `[master] session` is the only definition of who the master is (configuration,
  rarely written).
- The status hook records the terminal it runs in (`HC_TERMINAL_ID` / `TMUX_PANE`) and, when its
  session is the manifest's master, writes `.cl9/sessions/master.lock` (session, pid, terminal,
  time). Another session: no lock work. No master in the manifest: no-op.
- A second live instance of the master does not take the lock; it is marked duplicate and warned.
- One resolver (`master_lock(root)`) answers "is the master running, and where": the lock's
  session equals the manifest's, its pid is alive and is `claude`. `start`, `send`, `info` and the
  UI use only it.
- `start`: running → nothing; not running → resume the manifest's session; no session in the
  manifest → generate a uuid, record it once, launch `claude --session-id <uuid>`.
- `send` delivers to the terminal named in the lock.
- **BREAKING (internal)**: `.cl9/sessions/master`, `CL9_MASTER` and the pointer→manifest sync in
  `doctor` are removed; adapters' `running()` by terminal name is removed.

## Capabilities
### New Capabilities
(none)
### Modified Capabilities
- `session-status`: hook records terminal; master lock; duplicate warning; info uses the resolver.
- `start`: running check and fresh-session id via the lock and `--session-id`; pointer removed.
- `messages`: send targets the lock's terminal; guard uses the resolver.

## Impact
`src/cl9/hooks/status.sh`, `start.py`/adapters, `send`/`msg`, `info`, `doctor` (stale-pointer
removal step), `ui` (master state), e2e fake Claude (exports a terminal id, supports
`--session-id`), tests.
