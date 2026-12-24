# ADR 0005: Federation, step 1 — project index, restore, fan-out

**Date**: 2026-12-24
**Status**: Proposed
**Design**: docs/design.md §10

## Context
cl9 v2 standardizes projects (ADR 0001–0004). The next layer is the federation: one place that
knows all projects and can act across them. Two user stories drive it:

1. **Restore.** "I restarted my machine; bring the screen manager (Herdr today; tmux/cmux/others
   later) back into a defined state": the main session of every *active* project running in its
   space, nothing else.
2. **Fan-out.** "Send every active main agent the same message and collect the replies", as
   done by hand for the 2026-12-23 board-meeting briefings. cl9 defines how replies come back,
   not what is asked.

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
`[main] state = "active" | "inactive"`. Only active projects are restored and receive fan-out messages.
`cl9 activate` / `cl9 deactivate` set it. (Last-touched time is informational, not a state.)

### 3. Screen-manager adapter
A small interface, Herdr first:
```
running(project) -> Pane | None      # matched by label cl9.project=<name>
start(project)                       # space/tab from manifest [screen]; argv = [main] resume,
                                     # wrapped in `direnv exec` when the folder has an .envrc
send(pane, text, only_if_idle)       # for fan-out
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

### 5. Fan-out and collect (the briefing story, content-agnostic)
cl9 owns the **transport**, not the message: it does not know what a briefing is.
- `cl9 global send "<message>" [--to <project>…]` creates a request id, shows the target list
  (active projects with a running main session) and sends only with `--yes`. The message is the
  owner's text; cl9 appends one fixed instruction: write your reply to
  **`.cl9/replies/<request-id>.md`** with a YAML header (`project`, `request`, `date`,
  `status: done|partial|declined`).
- `cl9 global collect <request-id>` gathers the reply files into `~/.cl9/replies/<request-id>/`,
  lists who has not replied, and prints the paths (`--json` for tools). What the replies mean,
  and any rendering (a board deck, a digest), is up to the caller.
- Files first because every harness can write a file; an MCP endpoint can replace the transport
  later without changing the contract (path + header).
- Busy or blocked panes are skipped and reported, not interrupted.

### 6. Command layout: project-local vs. `cl9 global`
- `cl9 <cmd>` acts on the current project only: `init`, `doctor [--fix]`, `activate`, `deactivate`,
  `skill`.
- `cl9 global <cmd>` acts across the index: `ls [--check]` (moves from `cl9 ls`), `restore`,
  `send`, `collect`, and later `index prune`.

## Consequences
+ The reboot story becomes one command, with a dry run.
+ Replies come back in a fixed, machine-readable place; a board deck or digest can be built on top.
+ No new store: one index file plus manifests.
- Session ids change when a main session is replaced (notes, 2026-12-24); `cl9` must update
  `[main] session` when it starts a fresh one, or detect it from `~/.claude/sessions/<pid>.json`.
- Sending text into running agents is outward action; `--yes` is required every time.

## Out of scope for now
Index pruning and global scans, a web UI over sessions and states, hibernation of side sessions,
cross-project task routing, MCP transport.
