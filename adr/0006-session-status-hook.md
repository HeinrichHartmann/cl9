# ADR 0006: Session status via a local shell hook

**Date**: 2026-12-24
**Status**: Accepted; built (hook, start pointer), 2026-12-24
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
  `Notification` → blocked (needs permission or input), `SessionEnd` → ended. No per-tool events.
- The script extracts `session_id` from stdin with `sed` (no jq dependency) and writes, only when
  the state changed, via temp file + rename:
  `.cl9/sessions/<session-id>.status` with one line: `<state> <event> <iso-time> <pid>`.
  Two writes per normal turn; nothing while idle.
- **Master session first, others as a by-product.** The hook fires for every Claude session in the
  folder, so cl9 gets an overview of all sessions (id, start, last state, end): useful for "what ran
  when", but nothing depends on it. The master session is the one cl9 tracks, restores and messages:
  the one in `[master] session`. `cl9 start` launches it with `CL9_MASTER=1` after deleting
  `.cl9/sessions/master`; on `SessionStart` with `CL9_MASTER=1` the hook writes the session id to
  `.cl9/sessions/master` only when that file is missing (children inherit the variable, the first
  session wins). The master is detected by `CL9_MASTER` plus this pointer, not by a screen-manager
  label. `info` prefers the pointer; `doctor` warns when it differs from `[master] session` and
  `doctor --fix` copies it (and the resume command) into the manifest. Readers
  (`doctor`, `global ls`, `global restore`, `global msg send`) use the master session's file.
- `init` installs the script and merges cl9's hook entries into `settings.local.json` without
  touching other entries; `doctor` checks script version and registration; `doctor --fix` repairs.
- Narrow, deliberate exception to "cl9 does not write harness settings": only
  `.claude/settings.local.json`, only cl9's own entries, local only.
- Later, when cl9 ships an MCP server for messaging, the hooks may move to `mcp_tool`; the
  `.cl9/sessions/*.status` contract stays.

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
- Status files accumulate per session; `doctor` (or later `global index prune`) cleans up ended ones.

## Implementation status (2026-12-24)
- **Built** (`add-status-hook`): hook script, install and registration by `init` / `doctor --fix`, `doctor` check, `cl9 info` master state. `.claude/settings.local.json` is gitignored. Not built: cleanup of ended status files, updating `[master] session` for a fresh session (comes with `start`). The vocabulary change (`[master]`) is built (m0002).
