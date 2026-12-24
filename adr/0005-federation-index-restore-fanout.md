# ADR 0005: Federation, step 1 — project index, restore, fan-out

**Date**: 2026-12-24
**Status**: Proposed
**Design**: docs/design.md §10

## Context
cl9 v2 standardizes projects (ADR 0001–0004). The next layer is the federation: one place that
knows all projects and can act across them. Two user stories drive it:

1. **Restore.** "I restarted my machine; bring the screen manager (Herdr today; tmux/cmux/others
   later) back into a defined state": the master session of every *active* project running in its
   space, nothing else.
2. **Fan-out.** "Send every active master agent the same message and collect the replies", as
   done by hand for the 2026-12-23 board-meeting briefings. cl9 defines how replies come back,
   not what is asked.

Observations that shape it:
- Only **master sessions** are long-lived and worth restoring. Sub-agent and side sessions are
  short-lived and are not restored.
- Herdr already knows what is running and in which state; cl9 adds the programmable layer on top.
- `~/Projects/spaces.toml` was a hand-kept registry that duplicated what manifests now hold.
- v1's `state.db` as source of truth was part of what went wrong; state should be readable files.

## Decision

### 1. Project index: `~/.cl9/index.toml`
A small file listing known projects, nothing more:
```toml
next_id = 19
[[project]]
id = 7
path = "/Users/hhartmann/Projects/Math"
registered = 2026-12-24T09:21:34+01:00
# removed = 2027-…   tombstone when the folder or manifest is gone
```
- **Identity:**
  - `id`: a low integer (1, 2, 3, …), assigned by the index in registration order, only ever
    increasing, never reused (tombstoned ids stay taken). No UUIDs.
  - `name`: defaults to the folder name at `init`; renamed by editing the manifest. **The local
    manifest is authoritative**: renaming it locally renames the project globally. Names are unique
    across the index (`global doctor` errors on duplicates).
  - Consistency: folder name = project name = GitHub repo name (when there is an upstream), ideally.
    `doctor` **warns** when they differ and suggests renaming by hand; `--fix` never renames.
- Facts about a project stay in its manifest; the index only answers "which folders are projects".
- `init` registers; `doctor` checks the project is registered; `doctor --fix` registers it.
- Index-wide maintenance (`cl9 index prune`, tombstoning, rescans) is a global command and comes later.
- Plain TOML, written atomically (write temp, rename). No database until we need queries or history.

### 2. Active / inactive, as a label
Label `status = "active" | "inactive"` (see §6). Only active projects are restored.
`cl9 activate` / `cl9 deactivate` set it. (Last-touched time is informational, not a state.)

### 3. Screen-manager adapter
A small interface, Herdr first:
```
running(project) -> Pane | None      # matched by label cl9.project=<name>
start(project)                       # space/tab from manifest [screen]; argv = [master] resume,
                                     # wrapped in `direnv exec` when the folder has an .envrc
send(pane, text, only_if_idle)       # for fan-out
status(pane) -> idle|working|blocked|done
```
The manifest's `[screen]` gets what spaces.toml had: manager, space/tab ids, extra wrappers
(e.g. caffeinate). spaces.toml is then retired.

### 4. `cl9 restore` (the reboot story)
For every active project in the index: if its master session is not running, start it; otherwise
leave it. Idempotent; `--dry-run` shows the plan. Panes waiting at a trust or login prompt are
reported, never answered. The boot hook (today `.bin/boot-guardian`) brings up the guardian
session only; restoring the rest stays the owner's call (`cl9 restore`, or the guardian runs it
on request).

### 5. Messages: send, status, collect (content-agnostic)
cl9 owns the **transport**, not the message: it does not know what a briefing is.
Replies stay where they are written; cl9 stores no copies.

- `cl9 global msg send [sel] "<text>" --yes`: shows the targets (active projects with
  a running master session), sends the owner's text unchanged plus one fixed instruction: write your
  reply to **`.cl9/replies/<msg-id>.md` in your own project**, with a YAML header (`project`,
  `msg`, `date`, `status: done|partial|declined`). Skipped (busy/blocked) panes are reported.
- `cl9 global msg status <msg-id>`: per target, sent / replied / missing (and pane state).
- `cl9 global msg collect <msg-id>`: reads the reply files in place and prints them to stdout
  (`--json` for tools). Rendering (a deck, a digest) is the caller's business.
- Receiver side, project-local: `cl9 msg reply <msg-id>` (text from stdin or `-f FILE`) writes
  `.cl9/replies/<msg-id>.md` with the correct header; `cl9 msg ls` lists messages this project
  received and whether it replied. The instruction `send` appends is just "reply with
  `cl9 msg reply <msg-id>`"; the `cl9` skill documents it. The file format stays the contract, so a
  harness without cl9 on PATH can write the file directly.
- The only global state is the message record `~/.cl9/msgs/<msg-id>.toml` (text, time, targets),
  so status can tell "no reply" from "not asked". Replies live in the projects (gitignored `.cl9/`).
- Files first because every harness can write a file; an MCP endpoint can replace the transport
  later without changing the contract (path + header).

### 6. Labels and selection (Kubernetes concepts, minimal syntax)
Concepts copied from Kubernetes: every project has an **id** and free-form **labels**
(key = value); commands select projects by id/name or by label. No namespaces.

- **Labels** live in the manifest's `[labels]` table and are free-form; set them by hand (later
  `cl9 label key=value`). `type` becomes a label (suggested values: development, project, domain,
  operations, research, publishing; not enforced). `status` (active/inactive) is a label too.
  The live state of the master session (working/idle/blocked) is not a label; it comes from the
  status files (ADR 0006), so labels change only when the owner changes them.
  `name` and `parent` stay top-level fields and are also matchable as labels.
- **Selection** (what is implemented now):
  - a comma-separated list of ids: `cl9 global ls 3,7,12`;
  - one label selector: `-l key=value` (equality, a single pair), e.g. `-l type=development`.
  - Default: **all registered projects**. Commands whose meaning implies it add their own filter
    (e.g. `restore` only starts projects with `status=active`), and say so in the plan.
- **Growth rule:** further selector forms (`!=`, `in (…)`, `notin`, exists/`!key`, globs, field
  selectors for live status) are added only when needed, and then with exactly kubectl's syntax and
  semantics. Nothing kubectl-like with different meaning.
- Every command prints the resolved targets (id, name) before acting.

### 7. Acting on projects: `global doctor`, `global run`
- `cl9 global doctor [sel] [--fix --yes]`: check, or migrate and repair, each selected project
  ("upgrade all cl9 instances"); mirrors the project-local `doctor --fix`.
- `cl9 global run [sel] [--yes] -- <cmd>`: run a shell command in each project, inside its
  environment (`direnv exec <folder>` when there is an `.envrc`), one at a time, output and exit
  code per project. Stewardship rules: skip projects whose master agent is `working` (status hook)
  unless `--force`; show the plan and require `--yes`; stop at the first failure unless
  `--keep-going`; conflicts are reported, never resolved (e.g. `git rebase --abort`).

### 8. Command layout: project-local vs. `cl9 global`
- `cl9 <cmd>` acts on the current project only: `init`, `doctor [--fix]`, `activate`, `deactivate`,
  `msg reply|ls` (receiver side), `skill`.
- `cl9 global <cmd>` acts across the index: `ls`, `doctor [--fix]`, `run`, `restore`,
  `msg send|status|collect` (sender side), and later `index prune`; all take the selection of §6.
- Rule: a command that reaches into other projects lives under `global`.

## Consequences
+ The reboot story becomes one command, with a dry run.
+ Replies come back in a fixed, machine-readable place; a board deck or digest can be built on top.
+ No new store: one index file plus manifests.
- Session ids change when a master session is replaced (notes, 2026-12-24); `cl9` must update
  `[master] session` when it starts a fresh one, or detect it from `~/.claude/sessions/<pid>.json`.
- Sending text into running agents is outward action; `--yes` is required every time.

## Out of scope for now
Index pruning and global scans, a web UI over sessions and states, hibernation of side sessions,
cross-project task routing, MCP transport.
