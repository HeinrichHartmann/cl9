# ADR 0005: Federation, step 1 — project index, restore, briefings

**Date**: 2026-12-24
**Status**: Proposed
**Design**: docs/design.md §10

## Context
cl9 v2 standardizes projects (ADR 0001–0004). The next layer is the federation: one place that
knows all projects and can act across them. Two user stories drive it:

1. **Restore.** "I restarted my machine; bring the screen manager (Herdr today; tmux/cmux/others
   later) back into a defined state": the main session of every *active* project running in its
   space, nothing else.
2. **Briefings.** "Ask every active main agent the same question and collect the answers in a
   form cl9 defines", as done by hand for the 2026-12-23 board meeting.

Observations that shape it:
- Only **main sessions** are long-lived and worth restoring. Sub-agent and side sessions are
  short-lived and are not restored.
- Herdr already knows what is running and in which state; cl9 adds the programmable layer on top.
- `~/Projects/spaces.toml` was a hand-kept registry that duplicated what manifests now hold.
- v1's `state.db` as source of truth was part of what went wrong; state should be readable files.

## Decision

### 1. Project index: `~/.cl9/index.toml`
A small file listing known projects, nothing more:
```toml
[[project]]
path = "/Users/hhartmann/Projects/Math"
registered = 2026-12-24T09:21:34+01:00
# removed = 2027-…   tombstone when the folder or manifest is gone
```
- Facts about a project stay in its manifest; the index only answers "which folders are projects".
- `init` registers; `doctor` checks the project is registered; `doctor --fix` registers it.
- Index-wide maintenance (`cl9 index prune`, tombstoning, rescans) is a global command and comes later.
- Plain TOML, written atomically (write temp, rename). No database until we need queries or history.

### 2. Active / inactive, in the manifest
`[main] state = "active" | "inactive"`. Only active projects are restored and briefed.
`cl9 activate` / `cl9 deactivate` set it. (Last-touched time is informational, not a state.)

### 3. Screen-manager adapter
A small interface, Herdr first:
```
running(project) -> Pane | None      # matched by label cl9.project=<name>
start(project)                       # space/tab from manifest [screen]; argv = [main] resume,
                                     # wrapped in `direnv exec` when the folder has an .envrc
send(pane, text, only_if_idle)       # for briefings
status(pane) -> idle|working|blocked|done
```
The manifest's `[screen]` gets what spaces.toml had: manager, space/tab ids, extra wrappers
(e.g. caffeinate). spaces.toml is then retired.

### 4. `cl9 restore` (the reboot story)
For every active project in the index: if its main session is not running, start it; otherwise
leave it. Idempotent; `--dry-run` shows the plan. Panes waiting at a trust or login prompt are
reported, never answered. The boot hook (today `.bin/boot-guardian`) brings up the guardian
session only; restoring the rest stays the owner's call (`cl9 restore`, or the guardian runs it
on request).

### 5. `cl9 brief` (the briefing story)
- `cl9 brief "<question>" [--template board|status|…]` creates a request id, shows the target
  list (active projects with a running main session) and sends only with `--yes`.
- The message tells each agent to write its answer to **`.cl9/briefings/<request-id>.md`** in its
  own project, with a YAML header (`project`, `request`, `date`, `status: done|partial`) and the
  template's sections, and not to act on anything else.
- `cl9 brief collect <request-id>` gathers the files into `~/.cl9/briefings/<request-id>/`,
  lists who has not answered, and can render one document (e.g. the agentcanvas deck).
- Files first because every harness can write a file; an MCP endpoint can replace the transport
  later without changing the contract (path + header + sections).
- Busy or blocked panes are skipped and reported, not interrupted.

## Consequences
+ The reboot story becomes one command, with a dry run.
+ Briefings get a fixed, machine-readable format; the board deck can be generated.
+ No new store: one index file plus manifests.
- Session ids change when a main session is replaced (notes, 2026-12-24); `cl9` must update
  `[main] session` when it starts a fresh one, or detect it from `~/.claude/sessions/<pid>.json`.
- Sending text into running agents is outward action; `--yes` is required every time.

## Out of scope for now
Index pruning and global scans, a web UI over sessions and states, hibernation of side sessions,
cross-project task routing, MCP transport.
