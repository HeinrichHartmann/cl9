# ADR 0006: Session status via a local shell hook

**Date**: 2026-12-24
**Status**: Accepted; built (hook, master.pid), 2026-12-24. How it is used today: ADR 0024 section 5
**Design**: docs/design.md §10 (federation), ADR 0005

## Context
The federation needs each master session's state (working, idle and waiting for input, blocked on a
permission prompt, ended) and its current session id. Herdr parses an OSC status sequence; tmux
and plain terminals drop it. Environment variables cannot carry state back from a running
process. Claude Code hooks can: they fire on lifecycle events and receive JSON on stdin
(`session_id`, `cwd`, `transcript_path`, `hook_event_name`).

Hook types considered (Claude Code docs): `command` (spawns a process), `http` (needs a
listening local endpoint), `mcp_tool` (needs a running MCP server), `prompt`/`agent` (model
calls), plugin JS functions (Claude-specific). Measured on this machine: `sh` < 5 ms,
`python3` ~20 ms, the `cl9` CLI 30–60 ms per start.

## Decision
- cl9 **ships** one small POSIX shell script as part of the package (`src/cl9/hooks/status.sh`,
  versioned and tested with cl9). `init` / `doctor --fix` install it as `.cl9/hooks/status.sh`;
  `doctor` compares it with the packaged copy; `doctor --fix` replaces it after a cl9 upgrade. It registers as a `command` hook in the project's
  **`.claude/settings.local.json`** (local, gitignored by Claude Code, never committed).
- Events: `SessionStart` → started, `UserPromptSubmit` → working, `Stop` → idle (waiting for input),
  `Notification` → blocked, only for `notification_type` `permission_prompt` or `elicitation_dialog` (other
  types, e.g. the `idle_prompt` reminder about 60 s after each turn, change nothing), `SessionEnd` → ended. No per-tool events.
  Since ADR 0018 `StopFailure` (an API error) and `Interrupt` record idle too, and a `SessionStart` with source `compact`
  changes nothing: a prompt waits while the master is blocked, and a turn that breaks off must end.
- The script extracts `session_id` from stdin with `sed` (no jq dependency). **Only the master
  session is tracked** (changed by the master-pid change, 2026-12-24): the hook reads
  `[master] session` from `.cl9/project.toml` by line match and does nothing for any other session.
  For the master it writes `.cl9/master.pid` on every event (temp file + rename), `key=value` lines:
  `session`, `pid` (`$PPID`, the harness), `started` (the pid's start time), `terminal`
  (`tmux:<pane>`, `herdr:<id>` or `-`), `state`, `since`. "Running" means the session matches the
  manifest, the state is not `ended` and the pid is alive with the recorded start time; `start`,
  `send`, `info` and the UI use that one check. A second live instance of the master leaves the
  file alone and is told it is a duplicate. `CL9_MASTER`, the `.cl9/sessions/master` pointer and
  the per-session `.cl9/sessions/*.status` files are gone; `doctor --fix` deletes `.cl9/sessions/`.
- `init` installs the script and merges cl9's hook entries into `settings.local.json` without
  touching other entries; `doctor` checks script version and registration; `doctor --fix` repairs.
- Narrow, deliberate exception to "cl9 does not write harness settings": only
  `.claude/settings.local.json`, only cl9's own entries, local only.
- Later, when cl9 ships an MCP server for messaging, the hooks may move to `mcp_tool`; the
  `.cl9/master.pid` contract stays.

### Vocabulary
"Master session" / "master agent" replaces "main session" / "main agent" (2026-12-24). The manifest
table `[main]` becomes `[master]` through the first migration (standard 1 → 2, ADR 0004), which
also moves cl9 v1 leftovers out of `.cl9/`.

## Consequences
+ Screen-manager independent: Herdr, tmux and no manager read the same files; tests write them
  directly.
+ The current session id is always known, also after a fresh session replaces the main one.
+ < 5 ms per event, no Python or cl9 needed at hook time (works inside sandboxes).
- Claude-only for now; other harnesses need their own hook equivalent.
- Hooks load only after the folder is trusted (same prompt as today).

## Implementation status (2026-12-24)
- **Built** (`add-status-hook`): hook script, install and registration by `init` / `doctor --fix`, `doctor` check, `cl9 info` master state. `.claude/settings.local.json` is gitignored. Not built: cleanup of ended status files, updating `[master] session` for a fresh session (comes with `start`). The vocabulary change (`[master]`) is built (m0002).
