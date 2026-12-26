# ADR 0015: State reconciliation

**Date**: 2026-12-26
**Status**: Accepted; not built
**Changes**: 0005 §2 (active/inactive label, `activate`/`deactivate`), 0006 (where the hook reads the session),
0014 (where the Todoist project id lives). **Builds on**: 0004 (migrations), 0008 (plan and `--yes`).

## Context
`project.toml` mixes two things: what the owner wants (`provider = "github"`) and what cl9 found or
created (the master's session id, the Todoist project id). `status = "active"` is a label that only
`start` looks at, `activate` changes no pane, and nothing ends one. "Stopped" can mean on purpose or
broken. Yet `doctor` already works like `terraform plan` and `doctor --fix --yes` like `apply`.
This ADR names that model and applies it to everything, including the master agent.

## Decision

### 1. Spec, state, status, drift
| Term | Question | Where | Written by |
|---|---|---|---|
| **spec** | What should be? | `.cl9/project.toml` | the owner, or a command the owner runs |
| **state** | Which real things are ours? | `.cl9/state.toml` | cl9 only |
| **status** | What is there right now? | observed: pane, process, `gh`, `td`, `.cl9/master.pid` | nobody; read when needed |
| **drift** | Where do spec and status differ? | `cl9 doctor` | |

Spec and status are the Kubernetes terms. State is the Terraform one: it records that *this* session and
*this* Todoist project belong to the project, not how they are doing. `doctor --fix` shows the plan,
`--yes` applies it.

**The test for a value:** would the owner choose it? Then it is spec. Did cl9 get it back from creating
or registering something? Then it is state. Can it be asked for again at any time? Then it is status and
is not stored. (`master.pid` is the exception: the hook writes it because nobody else can see an agent's
status.)

### 2. What moves
```toml
# .cl9/state.toml: written by cl9, do not edit
uuid = "…"            # identity in the index
id = 4                # slot in the index
parent_uuid = "…"     # what the spec's `parent` resolved to

[master]
session = "…"         # the conversation to resume

[screen]
space = "…"           # the Herdr space (tmux: the session)

[tasks]
project = "…"         # the Todoist project
```
- `[master] resume` goes away: the command is built from harness, session and a new spec field `args`
  (e.g. `["--model", "Sonnet"]`).
- What a tool already records is not copied: the GitHub repository is git's `origin`.
- cl9 stops rewriting `project.toml`, except for migrations and commands that change the spec.

### 3. The target model
```toml
lifecycle = "active"   # active | inactive | archived: are we working on the project?

[master]
enabled = true         # should its agent be around?
```
**An agent always runs on a screen**: enabled means the project's space with the master on the first tab.
There is no separate setting for the screen, and no agent in the background. `enabled` counts only
while the project is active. Both default to the values above.

**The project owns its space.** One project has one space, named after it and recorded in the state; the
spec field `[screen] space` goes away. Every tab in it belongs to the project: the master first, then
whatever the project needs (editor, dev server, side agents). cl9 manages the space and the master's
tab. It does not create or rearrange the other tabs, and never touches a space no project owns.

| Spec | Agent | Overview | `doctor` | Messages to all |
|---|---|---|---|---|
| active, enabled | there | shown | yes | yes |
| active, not enabled | none | shown, "suspended" | yes | no |
| inactive | none | folded away | yes | no |
| archived | none | hidden | no | no |

### 4. The status of a master
- **screen**: `ok`, `misplaced` (the master is not on the first tab of the project's space), `missing`
- **agent**: `working`, `idle`, `blocked`, `missing`

### 5. How the master is reconciled
| Drift | `doctor --fix --yes` |
|---|---|
| should be there, is missing | opens the space if it is gone, and resumes the recorded session on its first tab |
| the recorded conversation no longer exists | starts a fresh one and records it |
| no session recorded | starts a fresh one and records it |
| another agent already runs in the folder | reports it and starts nothing; `cl9 adopt` records it |
| should not be there, is idle, and nothing else runs in the space | closes the space; the conversation is kept |
| should not be there, but it or another tab is busy | reports what is running and closes nothing |
| misplaced | reports it |

A pane closed by hand is drift and comes back. To keep it closed, change the spec.

### 6. Rules for every resource
- Reconciling never removes what holds work or knowledge: repositories, tasks, wiki, conversations.
- Something that exists and is not in the state is never taken over silently. `doctor` names it, and
  `cl9 adopt` records it (Terraform's `import`). This replaces writing ids into the manifest by hand.
- What the spec does not declare is left as it is (ADR 0013).
- Losing `state.toml` is repairable: uuid and id come from the index by path, the rest by adopting.

### 7. Commands
Each changes the spec and reconciles the master at once, so spec and status never part ways:
- `cl9 start`: the project is active and its master enabled; opens the screen in its space and resumes the
  recorded session (or starts a fresh one). Already running: only the spec is set.
- `cl9 suspend`: the master is not enabled; closes the whole space, the conversation is kept. Refused while
  the master is working or blocked or another tab runs something (a shell at its prompt does not count);
  it names what runs, and the spec is not changed either.
- `cl9 adopt master SESSION | tasks ID`: record an existing thing in the state.
- `activate` and `deactivate` go away: they changed the label and nothing else.
- After a reboot: `doctor --fix --yes` over all projects. Not `start`: it would wake the suspended ones too.

## Consequences
+ One model for panes, repositories, Pages and tasks. A new resource needs a spec field, a way to read
  its status and a step.
+ "Not running" is either wanted or drift, never unclear.
+ `project.toml` holds only decisions, so it can be read and reviewed.
- `doctor --fix --yes` over all projects now opens and closes panes.
- "State" and "status" are close; the documentation has to use them strictly.
- Claude Code deletes conversations after about 30 days without use. A project suspended for longer
  starts fresh, from wiki, tasks and git log: wrap up before suspending.
- Needs standard 4. The migration splits the manifest; projects without a status become active and
  enabled. The status hook reads the session from `state.toml`.

## Open
- Does Herdr leave a kept terminal closed after `hc kill`, and does an empty space disappear? To be tested
  before building.
- Spaces that exist today were made by hand. The migration records the one the master is in.
- The overview command (`cl9 list`) and the future of `cl9 global` are not decided here.
