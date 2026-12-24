# ADR 0001: cl9 v2 — Project Standard, not Session Manager

**Date**: 2026-12-23
**Status**: Accepted; built (core), 2026-12-24
**Supersedes**: ADR 0005, 0008, 0009, 0011, 0012 (session and profile management)

## Context

cl9 v1 tried to own the agent's setup: it started sessions, materialized profiles,
layered settings/MCP config and, with `isolation: "full"`, swapped the whole config
root (`CLAUDE_CONFIG_DIR`). In practice this did not work:

- **Harnesses insist on their own config.** Claude Code reads `~/.claude/` (auth, hooks,
  memory, global MCP) and the project's `.claude/` / `.mcp.json`, and keys sessions and
  memory by working directory. Overlays leak; full isolation breaks auth, memory and resume.
- **Every harness differs.** Wrapping config means chasing Claude, OpenCode, Codex
  separately, and the wrapper drifts on every upgrade.
- **Wrapper-started sessions lose native features**: `claude --resume`, the screen
  manager's agent status, remote sessions.

Meanwhile the setup that actually worked was plain: stock harness, started by the user
or the screen manager (Herdr), one long-running master session per project, resumed by
its own resume command.

**Decision in one line:** cl9 v2 standardizes **project setup and layout** so a
federation of projects can be run uniformly. It does **not** start, configure or track
agent sessions. Containment comes from **sandboxing**, not config isolation.

## Data model

| Entity | What it is | cl9's role |
|---|---|---|
| **Project** | A folder with a manifest: name, type, parent | Defines, scaffolds, lints |
| **Master session** | The project's one long-running lead agent: harness + session id + resume command | Records it; never spawns or owns it |
| **Screen manager** | The I/O environment around a harness: read the screen, read the conversation, send input. Herdr today; tmux or a cloud equivalent later. Optional. | Abstract interface; Herdr is the first implementation |
| **Harness** | The agent program: stock Claude Code, OpenCode, ... Optionally wrapped in a **sandbox** (nono); a nono profile *is* the harness's sandbox profile | Declares which harness and sandbox profile; does not configure the harness |
| **Tools** | Command-line tools the project needs on PATH (via direnv / shell profile) | Declares and checks availability; does **not** install or inject. The sandbox must allow them. (Symlink farms / Nix: option space, not decided.) |
| **MCP servers** | Planned. Declared in the harness's native project config (`.mcp.json`) | Declares, later checks |
| **Secrets / auth** | Inherited from the harness | None for now |
| **Tasks** | Beads (`.beads/`), `bd` available. Provider interface for later alternatives | Ensures present and working |
| **Wiki** | Always present: `wiki/schema.md` defines required header fields; markdown files in nested folders; `[[page]]` links optional | Scaffolds, lints headers |
| **Brief** | `AGENTS.md`: day-one onboarding for the master agent role ("you are joining today") | Scaffolds, lints presence/sections |
| **Git** | A concept cl9 knows: is it a repo, is it in sync with upstream, is the wiki checked in | Reports; does not enforce |

Every session, main or not, has at least: **a harness and a folder where it lives**.

### Vocabulary
- **master session / master agent** (not "master").
- **screen manager** for Herdr/tmux/screen (avoids clashing with "session").

## Project manifest

`.cl9/project.toml` (committed):

```toml
name = "Math"
type = "research"            # development | project | domain | operations | research | publishing
parent = ""                  # e.g. "HartmannIT" for client projects

[main]
harness = "claude"           # claude | opencode
session = "390ad04c-95fd-4da2-8014-bdf7a6806fc7"
resume = ["claude", "--resume", "390ad04c-95fd-4da2-8014-bdf7a6806fc7"]
sandbox = ""                 # nono profile name, or empty for none

[screen]
manager = "herdr"            # herdr | tmux | none
space = ""                   # screen-manager space id, filled when known

[tools]
cli = ["bd", "gh", "git"]    # must be on PATH inside the harness/sandbox

[tasks]
provider = "beads"
```

Local, uncommitted state (current screen ids, last doctor run) goes in `.cl9/local/`
(gitignored).

## Commands

| Command | Purpose |
|---|---|
| `cl9 init [path] [--type T]` | Scaffold or upgrade a project to the standard: manifest, `AGENTS.md`, `wiki/schema.md`, `.beads/`, `.gitignore` entries. Never overwrites existing content without `--force`. |
| `cl9 doctor [path]` / `cl9 lint` | Check compliance and report: manifest valid, brief present, wiki schema + headers, beads initialized, declared tools on PATH (inside sandbox if declared), git sync state, wiki committed. Exit non-zero on violations. |
| `cl9 ls` | List federation projects: name, type, parent, main harness, compliance, git state. |
| `cl9 resume [project]` | Print (not run) the master session's resume command, for a screen manager or user to execute. |

Explicitly **removed** from v1: `agent spawn/continue/fork`, profiles, mounts,
isolation modes, session DB, environment templates with Nix.

## Federation

- The set of projects is the registry (`~/.config/cl9/projects`), maintained by `init`
  and `ls`; `~/Projects/spaces.toml` becomes derived output, then goes away.
- Board-meeting briefings are generated from each project's manifest, beads, wiki and git
  facts. `doctor` compliance is what makes them reliable.
- A guardian agent (one master session over all projects) uses `ls`, `doctor` and the
  screen manager interface to brief and coordinate master agents.

## Python model

Everything is a Python class; the CLI is a thin layer over them.

```python
class Project:        root, manifest, name, type, parent, children
class MainSession:    harness: Harness, session_id, resume_argv, folder
class Harness:        name ("claude" | "opencode"), sandbox: SandboxProfile | None   # nono profile
class ScreenManager(Protocol):        # HerdrScreenManager first; tmux / cloud later
    def read_screen(t) -> str
    def read_conversation(t) -> list[Turn]
    def send(t, text) -> None
    def status(t) -> str
class TaskProvider(Protocol):         # BeadsProvider first
class Wiki:           root, schema, pages(), validate()
class Brief:          path (AGENTS.md), validate()
class GitState:       is_repo, ahead, behind, dirty, tracked(path)
class Federation:     projects(), get(name)          # backs `ls` and the master session
class Check / Finding                                  # `doctor` = list of Checks -> Findings
```

## Wiki standard

Reference implementation: Signals-2027.

| Path | Holds | Required |
|---|---|---|
| `wiki/index.md` | What this is, sections, conventions | yes |
| `wiki/schemas/page.schema.json` | Header fields every page has: `type`, `id`, `title`, `updated`, `sources` | yes |
| `wiki/<topic>.md` | Topic page: overview and rationale | — |
| `wiki/<topic>.d/<id>/<id>.md` | One page per entity, attachments beside it | — |
| `wiki/sources.d/` | Raw sources, never edited | — |
| `wiki/schemas/<kind>.schema.json` | Typed `data:` block for a page kind | optional |

`[[page]]` links are allowed but not required. `doctor` validates headers against the
page schema and checks the wiki is committed.

## Project relations

**Decision for now: flat on the file system, advisory parent links.**

- Every project is its own folder; no physical nesting in v2.
- `parent = "<name>"` in the manifest is **advisory**: it says who a project reports to.
  It grants no access and changes no behaviour.
- Siblings are independent.

**Intended relationship (guides agents, not yet enforced):**

| Direction | Meaning |
|---|---|
| **Down** (parent → child) | Supervisory: the parent may *read* the child's brief, tasks, wiki and git state, but *asks the child's master agent* instead of acting in its turf. |
| **Up** (child → parent) | The child knows who it reports to and the parent's goals, and can *request* things from the parent. It does not get blanket read access to the parent; needed context is handed down explicitly. |
| **Sideways** | No direct access; go through the common parent. |

**Future (not v2):** physical nesting, where a `.cl9/` folder marks a subproject inside a
parent folder, so the parent inherits read access and the child does not. Open problems:
sandbox profiles per subtree, beads finding the nearest `.beads/` upward, harnesses loading
parent instruction files, and sharing large common context (e.g. employer context) without
copying it into every child.

**Naming:** a project is named for what it *is*, not for the business it serves.
Example: EG-Levern is the association's *website* (a development project); the client
relationship, billing and mail belong to HartmannIT. Likewise Signals-2027 (conference
project management) and Signals-website (the site) are separate projects.

## Consequences

- cl9 becomes small and harness-agnostic; stock Claude and OpenCode just work.
- Projects gain committed files (`AGENTS.md`, `wiki/`, `.beads/`, `.cl9/project.toml`):
  this reverses the earlier "never modify project folders" rule.
- Remote/cloud sessions work because everything that matters is in the repo.
- Containment depends on nono adoption; without a sandbox profile, a harness runs
  with the user's normal permissions.

## Open questions

1. Tools availability: plain PATH check, or a symlink farm under `.cl9/bin`?
2. Release: v2 on `main` with v1 tagged `v1-final`, or a new package name?
3. Cross-project coordination (requests up, asks down) beyond the guardian hub: later.

Resolved: screen manager and all components are Python protocols/classes; wiki header
fields follow the Signals page schema; relations are flat with advisory parents.

## Implementation status (2026-12-24)
- **Built:** manifest (`.cl9/project.toml`), `cl9 init`, `cl9 doctor` / `lint` (manifest, identity, brief, cl9 section, wiki, tasks, tools, git, skill), wiki skeleton and header lint, brief scaffold, tool availability check, git state report, `cl9 skill install|status`.
- **Changed since:** `init` no longer upgrades and has no `--force`; it refuses on a cl9 project (upgrades are `doctor --fix`, ADR 0004). `cl9 ls` is replaced by `cl9 broadcast info` / `cl9 global ls` (ADR 0005). The wiki schema is `wiki/schemas/page.schema.json`, not `wiki/schema.md`.
- **Dropped:** `cl9 resume`; `cl9 start` resumes the recorded master session (ADR 0005), so no separate command.
- **Not built:** MCP server declaration/check, sandbox (nono) beyond recording the profile name.
