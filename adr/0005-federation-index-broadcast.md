# ADR 0005: Federation, step 1 — project index, labels, broadcast

**Date**: 2026-12-24
**Status**: Accepted; partly built (index, broadcast, start), 2026-12-24
**Changed by** (not built yet): 0026 (no numeric `id` and no tombstones; projects are selected by name or uuid), 0025 (`list` and `broadcast` also reach projects on other machines)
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

### 1. Project index: `$CL9_HOME/index.toml` (default `~/.cl9`)
A small file listing known projects, nothing more. **It is the only source** for "all projects" and
for a project's children: cl9 assumes no projects root folder and finds projects only through the index. A project is any folder with `.cl9/project.toml` that is registered, wherever it is.
No backward compatibility: standard-1 projects are upgraded and registered by `cl9 doctor --fix`
(migration 0002, ADR 0004).
```toml
next_id = 19
[[project]]
id = 7
uuid = "b0a1…"
path = "/Users/hhartmann/Projects/Math"   # resolved
registered = 2026-12-24T09:21:34+01:00
```
- **Four concerns:**
  - `uuid`: identity, generated once at `init`, never changes; recorded in the manifest and the
    index. `doctor` classifies a folder by uuid: unregistered, moved (registered path gone) or
    copied (registered path still holds that uuid).
  - `id` (*goes away, ADR 0026*): the index slot, a low integer (1, 2, 3, …) assigned in registration order, only ever
    increasing, never reused (also after an entry is removed); mirrored into the manifest; used for
    selection.
  - `path`: location, stored resolved so symlinked spellings are one entry.
  - `name`: a label, defaults to the folder name at `init`, set in the manifest. Names may clash;
    `doctor` warns in both. Folder name = project name = GitHub repo name is only a convention
    that `doctor` warns about; `--fix` never renames.
- **Parent links** record `parent` (name, for humans) and `parent_uuid`; the uuid decides, else the
  name resolves through the index (lowest id, with a warning when ambiguous). `doctor --fix` fills
  `parent_uuid`. A project's children are the registered projects whose parent link resolves to it;
  a child's `init` edits nothing in its parent.
- Facts about a project stay in its manifest; the index only answers "which folders are projects".
- `init` registers and refuses on an initialised folder; `doctor` checks registration;
  `doctor --fix` registers, updates moved paths and upgrades older standards.
- Index-wide maintenance lives under `cl9 global` (§7).
- Plain TOML, written atomically (write temp, rename), no locking. No database until we need
  queries or history.

### 2. Active / inactive, as a label
*To be replaced by `lifecycle` and `master.enabled`, ADR 0015.*

Label `status = "active" | "inactive"` (see §6). Only active projects are restored.
`cl9 activate` / `cl9 deactivate` set it. (Last-touched time is informational, not a state.)

### 3. Screen-manager adapter
A small interface, Herdr first (tmux and a fake for tests next):
```
running(project) -> Pane | None      # matched by label cl9.project=<name>
start(project)                       # space/tab from manifest [screen]; argv = [master] resume,
                                     # wrapped in `direnv exec` when the folder has an .envrc
send(pane, text)
```
The master session's live state comes from the status files (ADR 0006), not from the adapter.
The manifest's `[screen]` gets what spaces.toml had (manager, space/tab ids, wrappers such as
caffeinate); spaces.toml is then retired.

### 4. One command set: `cl9 <cmd>` local, `cl9 broadcast [sel] <cmd>` everywhere
Every command is written once, for **this project**. Acting on many projects is a single
generic command:

```
cl9 <cmd> [args]                      # this project (found by walking up to .cl9/)
cl9 broadcast [-l key=value] [--yes] [--keep-going] [--json] [IDS] <cmd> [args]   # options first
```
`broadcast` resolves the selection from the index (§6), then calls the command's function for each selected
project, one at a time, in one process; what it starts runs in the project's folder and environment (ADR 0016). Output is prefixed per project;
`--json` aggregates the commands' JSON output. It confirms once (target list + command, `--yes`),
stops at the first failure unless `--keep-going`, and prints a summary (ok / failed / skipped).

Local commands (each meaningful alone and under broadcast):

| Local command | Alone | Under `broadcast` |
|---|---|---|
| `cl9 info` | one-line summary (id, name, labels, master status) | the portfolio list (replaces `ls`) |
| `cl9 doctor [--fix]` | check / migrate and repair this project | upgrade all cl9 projects |
| `cl9 run -- <cmd>` | run a shell command in this project's environment | stewardship, e.g. `git pull --rebase` |
| `cl9 start` | start the master session if it is not running (only if `status=active`) | the reboot restore |
| `cl9 send "<text>"` | message this project's master agent | fan-out |
| `cl9 msg ls / show <id>` | messages sent here and their replies | collect replies across projects |
| `cl9 msg reply <id>` | the receiving agent writes its reply | (not broadcast) |

Guards live in the local command, so they hold with or without broadcast: `run` and `send` refuse
when the master agent is `working` (status hook) unless `--force`; `start` never answers trust or
login prompts. `broadcast` only reports skips.

### 5. Messages: send, show, reply (content-agnostic)
cl9 owns the **transport**, not the message: it does not know what a briefing is.
- `cl9 send "<text>"` (usually via `cl9 broadcast send …`): delivers the owner's text unchanged to
  the master session, with the clause "(reply with `cl9 msg reply <msg-id>`)" appended to its last
  line. `broadcast`
  passes one shared msg id to all targets (`CL9_MSG_ID`); alone, `send` creates one.
- Each project records what it was sent: `.cl9/msgs/<msg-id>.sent` (text, time). The reply goes to
  `.cl9/msgs/<msg-id>.reply.md` with a YAML header (`project`, `msg`, `date`,
  `status: done|partial|declined`). `cl9 msg reply <id>` writes it (stdin or `-f FILE`); a harness
  without cl9 can write the file directly.
- `cl9 msg show <id>` prints sent / replied / missing and the reply; `cl9 broadcast msg show <id>`
  is the collection across projects, to stdout. No global copies and no global message store:
  everything lives in the projects (gitignored `.cl9/`), the index only says where they are.
- Files first because every harness can write a file; an MCP endpoint can replace the transport
  later without changing the contract (paths + header).

### 6. Labels and selection (Kubernetes concepts, minimal syntax)
Concepts copied from Kubernetes: every project has an **id** and free-form **labels**
(key = value); commands select projects by id or by label. No namespaces.

- **Labels** live in the manifest's `[labels]` table and are free-form; set them by hand (later
  `cl9 label key=value`). `type` becomes a label (suggested values: development, project, domain,
  operations, research, publishing; not enforced). `status` (active/inactive) is a label too.
  The live state of the master session (working/idle/blocked) is not a label; it comes from the
  status files (ADR 0006), so labels change only when the owner changes them.
- **Selection** (what is implemented now): a comma-separated list of ids (`3,7,12`) and/or one
  label selector `-l key=value` (equality, a single pair). Default: **all registered projects**.
  Commands whose meaning implies a filter apply it themselves (e.g. `start` only acts when
  `status=active`) and say so.
- **Growth rule:** further selector forms (`!=`, `in (…)`, `notin`, exists/`!key`, globs, field
  selectors for live state) are added only when needed, and then with exactly kubectl's syntax and
  semantics. Nothing kubectl-like with different meaning.
- `broadcast` prints the resolved targets (id, name) before acting.

### 7. `cl9 global`: only truly global state
`cl9 global` is reserved for state that belongs to no single project: the index (and later other
files under `~/.cl9/`). It never acts *inside* projects; that is `broadcast`'s job.
- `cl9 global ls`: the index as stored (id, name, path, registered/removed), without running
  anything in the projects (for the live view: `cl9 broadcast info`).
- `cl9 global doctor [--fix --yes]`: index health: duplicate names, entries whose folder or
  manifest is gone (fix: tombstone).
- Later: `cl9 global prune` (drop tombstones).

## Consequences
+ The reboot story becomes one command: `cl9 broadcast start`.
+ One implementation per command; `broadcast` is the only cross-project code path, so there is
  no "global" twin of any command to keep in sync.
+ Replies come back in a fixed, machine-readable place; a board deck or digest can be built on top.
+ No new store: one index file plus manifests; messages and replies live in the projects.
- Session ids change when a master session is replaced (notes, 2026-12-24); `cl9` must update
  `[master] session` when it starts a fresh one, or detect it from `~/.claude/sessions/<pid>.json`.
- Sending text into running agents is outward action; `--yes` is required every time.

## Out of scope for now
Index pruning, a web UI over sessions and states, hibernation of side sessions,
cross-project task routing, MCP transport.

## Implementation status (2026-12-24)
- **Built (§1, §4, §6, §7 mostly):** index `$CL9_HOME/index.toml` with uuid/id/path; parent links with `parent_uuid`; `doctor` unregistered/moved/copied; manifest `[labels]`; `cl9 info`, `cl9 run`, `cl9 broadcast` (ids, `-l key=value`, confirmation for changing commands, `--keep-going`, `--json`; options before ids), `cl9 global ls`; `cl9 global doctor [--fix --yes]` (§7: tombstones, index backup); §2 `cl9 activate`/`deactivate` (set the `status` label). OpenSpec: `project-index`, `global-doctor`, `broadcast`, `project-labels`.
- **Planned:** `[screen]` fields and retiring spaces.toml (OpenSpec change `add-screen-config`).
- **Built:** §3 adapters (tmux, herdr) with `start` and `send`; §5 `cl9 send`, `cl9 msg reply/ls/show` (OpenSpec `messages`). The herdr `start` also labels terminals `herdr.space=<space>` and `herdr.tab=<space>-master` (space from `[screen] space`, else a slug of the name), since Herdr only shows labelled terminals.
- **Not built:** `cl9 global prune`, `cl9 label`.
