# cl9 v2 design

Status: draft, 2026-12-24. Decisions are recorded as ADRs in `adr/` and measured against `principles.md`; this document is the
overall picture that ties them together. Read it before building a feature.

## 1. What cl9 is

cl9 is a **project standard** for a portfolio of agent-run projects (one folder, one main
agent, one owner). It scaffolds projects (`init`), checks them (`doctor`/`lint`), upgrades
what it owns (`upgrade`) and lists them (`ls`). It does not start, configure or track agent
sessions (ADR 0001).

## 2. Ownership principle

Every file has one owner. cl9 writes only what it owns and never edits content it does not own.

| Thing | Owner | cl9's role |
|---|---|---|
| `cl9.toml` (manifest) | the owner, committed | writes, validates |
| `.cl9/` (state, generated `AGENTS.md`, local) | cl9, **gitignored, never committed** | writes, validates |
| `.cl9/local/` | the project (scratch) | creates |
| `AGENTS.md` (body) | the project's master agent and the owner | creates once from a template, never edits |
| `AGENTS.md` pointer line | **cl9** | one line pointing to `.cl9/AGENTS.md` (ADR 0003) |
| `wiki/` layout, schema, page headers | **cl9** | scaffolds, lints, migrates (§9) |
| `wiki/` page content | the project | never rewritten by cl9 |
| Task setup (`.beads/` config, prefix, conventions) | **cl9** (data format: beads) | `init` creates it, migrates (ADR 0002, §9) |
| Task content (issues) | the project writes them; **cl9 guarantees they survive** | migrated losslessly (§9.5) |
| Git hooks | the owner | none installed (§4.3) |
| Harness settings (`.claude/`, `.codex/`, `.cursor/`, `opencode.json`) | the harness / the owner | **not written by cl9** |
| Global skills (`~/.agents/skills/<name>`, linked from `~/.claude/skills`) | the tool that ships them | `cl9 skill install` for cl9's own skill |

Consequence: cl9 integrates with agents through exactly two channels, `.cl9/AGENTS.md` reached
by one pointer line in the committed brief, and global skills (loaded on demand). It does
not install per-harness settings, hooks or rules.

## 3. Findings that shaped this (2026-12-24)

- **Harness start-up files.** Claude Code reads `CLAUDE.md`, or `AGENTS.md` when no `CLAUDE.md`
  exists, plus `.claude/rules/*.md` and `@imports`. OpenCode and Codex read `AGENTS.md`. The
  only file every harness reads is `AGENTS.md` (with `CLAUDE.md` as a symlink to it).
- **Skills.** `~/.agents/skills` is the shared location (OpenCode, Codex); Claude Code reads
  only `~/.claude/skills`. openspec's convention: real copy in `~/.agents/skills/<name>`,
  relative symlink from `~/.claude/skills/<name>`. cl9 follows it.
- **`bd init` does three jobs** (tracker, git hooks, agent integration). In Signals-2027 one
  `bd init` commit touched ~20 files in five tool folders (`.claude/settings.json`,
  `.codex/*`, `.cursor/hooks.json`, `.agents/skills/beads/`, `.beads/hooks/*`) and created
  `AGENTS.md` with three overlapping beads sections: unfenced starter text, a
  `BEGIN BEADS INTEGRATION v:1 profile:minimal hash:…` block and a `BEGIN BEADS CODEX SETUP`
  block. Each recipe is idempotent on its own block but unaware of the others.
- **Fenced, versioned blocks work.** The beads `BEGIN … v:1 … hash:… / END` pattern lets a tool
  find, version and replace its block and detect hand edits. Its problem is multiple tools and
  recipes each adding their own; cl9 fixes that by owning one section only.

## 4. Tasks (ADR 0002, 0019)

### 4.1 Decision
A project on GitHub has its tasks in the **issues** of its repository (`tasks.provider = "github"`, ADR 0019); one without has them in **beads**. A Todoist project (ADR 0014) or a Linear project (ADR 0017) can be chosen; the rest of this section is about beads. No TODO files, no
second tracker. `cl9 task create --to PROJECT` leaves a task for another project.

### 4.2 Responsibilities
| Job | Who | How |
|---|---|---|
| Create the tracker | `cl9 init` | `bd init --skip-agents --skip-hooks --non-interactive [-p <prefix>]` |
| Teach agents to use it | `.cl9/AGENTS.md` | short: "tasks live in beads; `bd ready`, `bd prime` for full context" |
| Beads workflow detail | beads skill, installed globally once | `~/.agents/skills/beads`, linked from `~/.claude/skills` |
| Per-harness beads settings | nobody | not installed |
| Check | `cl9 doctor` | `.beads/` exists, `bd` on PATH, no beads blocks in `AGENTS.md` (suggest `bd setup <recipe> --remove`) |

cl9 runs bd as `$CL9_BD` (default `bd`), like `CL9_CLAUDE` for the harness: the override only
configures the provider's executable; tests use it for the fake bd (`tests/e2e/bin/fake-bd`).

### 4.3 Git hooks: none
**Philosophy: cl9 does not hook into git.** Agents get up to speed by *reading* history
(`git log`, diffs, beads, the wiki), not by running code on commit, merge or checkout. Git
belongs to the owner; cl9 never sets `core.hooksPath` or writes hook files.

Findings (2026-12-24, Signals-2027): `bd init` set `core.hooksPath=.beads/hooks` and installed
five shims calling `bd hooks run`. Their documented purpose is JSONL export on pre-commit (only
with `export.auto`, off here), legacy JSONL import on merge/checkout (only without a Dolt remote;
one is configured), agent trailers on prepare-commit-msg, and chaining displaced hooks. None
applies: issues sync via `bd dolt push/pull`. The take-over has real costs: the owner's 20 MB
pre-commit check now sits above the beads block and `exit`s before it, and upstream reports
hooks silently skipped without `bd` on PATH (#6751), stranded on repo moves (#5853) and broken in
worktrees (#1127).

- cl9 runs `bd init` with `--skip-hooks`. Hooks that are there already are the owner's: `doctor` neither reports nor
  removes them (ADR 0016).
- Revisit only if JSONL export is turned on (then the pre-commit export matters).

### 4.3a bd init and git
`bd init` always ends with a git commit ("bd init: initialize beads issue tracking"), also
with `--skip-agents --skip-hooks --non-interactive`, and that commit includes anything already
staged (reproduced 2026-12-24; upstream #1989; no `--no-commit`), and unstaged or untracked changes in its
integration files (`.gitignore`, `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/`, `.cursor/`, `.agents/`;
reproduced with bd 1.3.4). Its own part is beads' config (`config.yaml`, `metadata.json`, `.gitignore`,
README), which the beads docs mark git-tracked; issues stay in Dolt (`refs/dolt/data`). So cl9 skips the
step, and `doctor` says why, while anything is staged or those files have changes. Outside a git repo `bd init`
creates one. **Policy: we follow beads here, no override.** cl9 does
not undo or wrap the commit; a clean history is not a goal. cl9 prints that it runs `bd init` and that bd commits.

### 4.4 Migration of existing projects
For projects already set up by
`bd init`: keep `.beads/`; remove the agent integration with `bd setup <recipe> --remove` per
recipe; move any hand-written beads notes out of `AGENTS.md` (the skill covers them). Nothing is
removed automatically.

## 5. Agent bootstrap: `.cl9/AGENTS.md` + one pointer line (ADR 0003)

**Rule: portfolio facts never go into git.** Many project repos are public (copytype is);
parent/child names, clients, session ids and the management setup are the owner's private
business. So everything cl9 knows lives in `.cl9/`, which is gitignored as a whole.

- `.cl9/AGENTS.md`: generated by cl9 from the manifest (header `generated by cl9 v:<version>`;
  never edited by hand). Content: project name and type, who it reports to, sub-projects, turf
  rules, where tasks, wiki and scratch live, "use the `cl9` skill, check with `cl9 doctor`".
- The committed brief (`AGENTS.md`, and `CLAUDE.md` if it is a separate file) gets exactly one line:
  `This project is managed via cl9 (agentic workflow federation); for details see @.cl9/AGENTS.md`.
  Claude Code follows it as an `@` import (inside the project: no approval prompt); other harnesses
  read it as a pointer; in a clone without `.cl9/` it is harmless.
- `init` writes both; `doctor --fix` regenerates `.cl9/AGENTS.md` when stale, adds a missing
  pointer and removes the fenced section earlier pilots wrote into `AGENTS.md`.
- `doctor`: `.cl9/` not ignored or tracked (error), `.cl9/AGENTS.md` missing/stale, pointer missing,
  legacy fenced section present (warn).
- Consequence for federation (§10): a fresh clone carries no cl9 state; the portfolio exists on
  the owner's machine. Acceptable.

## 6. Skills

`cl9 skill install` writes `~/.agents/skills/cl9/SKILL.md` (stamped with the cl9 version) and the
relative link `~/.claude/skills/cl9`. Other tools' skills (beads) are installed globally by their
own installers, not per project. `doctor` checks the cl9 skill is present and current.

## 7. Commands (target)

| Command | Does |
|---|---|
| `cl9 init PATH -t TYPE [--parent] [--session] [--agent NAME] [--agent-args ARGS]` | manifest, `.cl9/AGENTS.md` + pointer, wiki skeleton, `.cl9/local`, beads tracker |
| `cl9 doctor [PATH] [--fix]` (`lint`) | what differs from the standard and the manifest; `--fix` repairs it and prints what is left (ADR 0016) |
| `cl9 skill install / status` | global skill |
| `cl9 info [--json]` | this project: uuid, name, type, labels, standard, path |
| `cl9 run -- CMD` | run CMD in the project's folder and environment |
| `cl9 broadcast [-p PROJECTS] [-l k=v] CMD` | `cl9 CMD` in each selected project (portfolio list: `broadcast info`; check all: `broadcast doctor`) |
| `cl9 global ls` | the index as stored |
| `cl9 daemon run / install / uninstall / status` | cl9d: the UI for all projects and the scheduled prompts (ADR 0018) |
| `cl9 cron list` | the owner's schedule and what became of it |

## 8. Open questions

- Should `upgrade` be part of `doctor --fix`? Leaning separate: `upgrade` runs versioned
  migrations (§9), `--fix` repairs drift within the current standard.
- OpenCode: deferred. Claude Code is the supported harness for now; OpenCode paths are fixed
  when we start using it.
- Whether the cl9 section should also list tools/MCP from the manifest.

## 9. Versions and migrations (ADR 0004)

### 9.1 Two kinds of content
| Owned by cl9: upgraded when cl9 upgrades | Left to the project: never changed by an upgrade |
|---|---|
| `cl9.toml` format | `AGENTS.md` apart from the pointer line |
| `.cl9/AGENTS.md` and the pointer line | wiki page *content* (prose) |
| task setup: beads config, prefix, labels/conventions, **and the task store itself** | individual tasks' wording |
| wiki layout, `schemas/page.schema.json`, page header fields | code, documents, scratch |
| | git hooks, harness settings, `.envrc`, tool installs |
| the global cl9 skill | |

The rule: if cl9 defines the shape, cl9 may migrate it; if the project wrote the substance,
cl9 does not touch it. A migration that must touch project content (e.g. renaming a wiki header
field in every page) is allowed only because the header format is cl9's; it changes the
structure, never the prose.

### 9.2 Standard version
- The manifest records the standard a project is on: `standard = N` in `cl9.toml`.
  This is separate from the cl9 package version: many releases share one standard; the
  standard only bumps when a migration exists.
- `doctor` compares it with the current standard: older → warn "N migrations pending,
  run `cl9 doctor --fix`"; newer → error "upgrade cl9".

### 9.3 Migrations
- Live in the package as `src/cl9/migrations/NNNN_<slug>.py`, numbered, applied in order,
  each moving `standard` from N-1 to N.
- Each migration has `WHAT` (its name for the user) and `run(root)`, works on the raw files, and touches only
  cl9-owned content. `cl9 doctor` names the pending ones; `cl9 doctor --fix` runs them first, then the repairs.
- **Mechanical vs. judgment.** Mechanical steps (rename a field, move a folder, rewrite the
  fence) are code. Steps that need judgment (split a page, re-file tasks, rewrite a brief to
  new sections) are **migration skills**: the migration ships instructions
  (`migrations/NNNN_<slug>.md`), `upgrade` prints them for the project's master agent, and the
  project stays on N-1 until the agent finishes and `doctor` passes the migration's check.
- Git is the safety net: `doctor --fix` works on a dirty tree (ADR 0008) and leaves its
  changes uncommitted for review next to the project's own edits.
- Portfolio: `cl9 broadcast doctor` shows each project's standard; upgrades run per project, never
  in bulk without looking at `broadcast doctor` first.

### 9.4 What we expect to get wrong
The owned/left boundary will move. Moving something *into* cl9 ownership is itself a
migration (with a migration skill to reconcile what the project did by hand); moving something
*out* is a release note, and cl9 simply stops checking it.

### 9.5 Task and wiki data: lossless by contract
cl9 owns the task and wiki *systems*, so it is responsible for their data surviving every change.

- **Upgrading the beads setup** (config, prefix, conventions, a beads version bump): every
  issue survives with id, status, history, links and comments. A migration that cannot prove
  this (count and id set before == after) aborts.
- **Changing task technology** (e.g. beads → Linear or another tracker): a migration moves
  *everything*: open and closed issues, dependencies, comments, history where the target can hold
  it, plus an id map (old id → new id) kept in the project so old references in commits and wiki
  pages still resolve. The old store is kept read-only until the owner removes it.
- **Wiki**: structural migrations rewrite headers and paths, never prose; links are rewritten via
  the same id-map approach when ids or paths change.
- cl9 never degrades task content: no dropping closed issues, comments or fields to fit a
  target. If the target cannot hold something, the migration keeps it in an export file and says so.

## 10. Federation layer (ADR 0005)

cl9 owns the contract a federation relies on, and builds its first step.

**Contract (standardized now):** discovery via the project index `$CL9_HOME/index.toml` (default `~/.cl9`) plus
manifests, with no projects root; identity (`uuid`), label `name`, `path` and relations (`type`, `parent` + `parent_uuid`); read interfaces (beads,
wiki, git, `[master]`); `--json` status (to add); turf rules in `.cl9/AGENTS.md`.

**Step 1 (to build):**
- Index `$CL9_HOME/index.toml`: the only source of "all projects" and children. A set of entries: `uuid`, resolved
  `path`, time of registration (ADR 0026); a removed project is deleted from it. `init` registers and refuses on an
  initialised folder; `doctor` checks (unregistered / moved / copied, by uuid); `doctor --fix`
  registers, updates moved paths and runs migrations; pruning later. No backward compatibility.
- Identity: `uuid` identifies, the name or the beginning of the uuid selects (exactly one project, else nothing), `path` locates, `name` is a label that may clash (doctor
  warns); the local manifest is authoritative for the name; doctor warns if folder, name and GitHub
  repo differ (never renames).
- Labels: free-form `[labels]` in the manifest; `status` (active/inactive) is a label; `type` is still a manifest field and selectable as the label `type`.
- **One command set:** every command is project-local (`cl9 info|doctor|run|start|send|msg`);
  `cl9 broadcast [-p names-or-uuids] [-l key=value] <cmd>` calls the same function for each selected project, with one confirmation and a summary. Guards live in the local commands.
- Selection now: `-p`, comma-separated, and one `-l key=value`; default all; more selector forms only
  when needed, with exact kubectl semantics.
- Messages: `send` delivers text + "reply with `cl9 msg reply <id>`"; sent/reply files in each
  project's `.cl9/msgs/`; `cl9 broadcast msg show <id>` collects. cl9 owns the transport only.
- Screen-manager adapter (Herdr, then tmux and a fake); `[screen]` (`manager`, `space`, `editor`,
  `wrap`) replaces spaces.toml. `wrap` is an argv prefix for the master (e.g. `["caffeinate", "-i"]`), `editor` a
  command line for the editor pane (empty = none); direnv is derived (`.envrc` and direnv on PATH), not stored.
  The agent's `command()` is the one place that builds the master's command line (ADR 0016). Missing keys read as defaults; no standard bump. spaces.toml is retired by a
  one-time import outside cl9.
- `cl9 global` only for truly global state: the index (`global ls`, `global doctor`, later
  `prune`). It never acts inside projects; that is `broadcast`.

- Scheduled prompts (ADR 0018): `cl9d` serves the UI for all projects and sends the prompts of the owner's
  `$CL9_HOME/cron.toml` the way `send` does, to masters that are ready, at most once. No project has a schedule of its own, the
  UI cannot change it, and `cl9d` starts no agent.

Only master sessions are long-lived and restored; sub-agents are short-lived. Anything that changes
the contract is a standard bump with a migration (§9).
