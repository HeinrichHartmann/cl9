# ADR 0015: State reconciliation

**Date**: 2026-12-26
**Status**: Superseded by ADR 0024 (the agent, `state.json`) and 0031 (suspending is `export`), 2026-12-31. Its terms spec, state, status and drift (§1) live on in `docs/principles.md` §6; the rest was never built and is dropped
**Structure**: 0016 (`Project` and providers). **Changes**: 0005 §2 (active/inactive label, `activate`/`deactivate`), 0006 (where the hook reads the session),
0014 (where the Todoist project id lives). **Builds on**: 0004 (migrations), 0008 (backups, no clean-tree check).

## Context
`project.toml` mixes two things: what the owner wants (`provider = "github"`) and what cl9 found or
created (the master's session id, the Todoist project id). `status = "active"` is a label that only
`start` looks at, `activate` changes no pane, and nothing ends one. "Stopped" can mean on purpose or
broken. Yet `doctor` already compares what should be with what is, and `doctor --fix` makes them equal.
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
*this* Todoist project belong to the project, not how they are doing. `doctor` shows the drift
(each part's `diff`), `doctor --fix` removes it (each part's `fix`).

**The test for a value:** would the owner choose it? Then it is spec. Did cl9 get it back from creating
or registering something? Then it is state. Can it be asked for again at any time? Then it is status and
is not stored. (`master.pid` is the exception: the hook writes it because nobody else can see an agent's
status.)

### 2. What moves
```toml
# .cl9/state.toml: written by cl9, do not edit
uuid = "…"            # identity in the index
parent_uuid = "…"     # what the spec's `parent` resolved to

[agent]
session = "…"         # the conversation to resume

[screen]
space = "…"           # the Herdr space (tmux: the session)

[tasks]
project = "…"         # the Todoist project
```
- `resume` goes away: the command is built from the harness profile (ADR 0020) and the session.
- What a tool already records is not copied: the GitHub repository is git's `origin`.
- cl9 stops rewriting `project.toml`, except for migrations and commands that change the spec.

### 3. The target model
```toml
lifecycle = "active"   # active | inactive | archived: are we working on the project?

[screen]
open = true            # should it have its space?
manager = "herdr"
editor = "emacsclient -nw ."

[agent]
enabled = true         # should its agent be around?
harness = "claude"
```
All three are written out in every manifest. (`[agent]` was `[master]`; the agent's role is still called master.)

**An enabled agent needs an open screen**; there is no agent in the background. The reverse is fine: a
space with only an editor and a shell. `open` and `enabled` count only while the project is active.

**The project owns its space.** One project has one space, named after it and recorded in the state; the
spec field `[screen] space` goes away. Every tab in it belongs to the project: the agent first, then
whatever the project needs (editor, shell, dev server). cl9 manages the space, the agent's tab and the
editor. It does not create or rearrange other tabs, and never touches a space no project owns.

| Spec | Space | Agent | Overview | `doctor` | Messages to all |
|---|---|---|---|---|---|
| active, open, enabled | yes | yes | shown | yes | yes |
| active, open, not enabled | yes | none | shown | yes | no |
| active, closed | none | none | shown, "suspended" | yes | no |
| inactive | none | none | folded away | yes | no |
| archived | none | none | hidden | no | no |

### 4. The status of screen and agent
- **screen**: `open`, `misplaced` (the agent is not on the first tab of the project's space), `closed`
- **agent**: `working`, `idle`, `blocked`, `missing`

### 5. How screen and agent are reconciled
| Drift | `doctor --fix` |
|---|---|
| the space should be open and is not | opens it, with the editor |
| the agent should be there and is not | resumes the recorded session on the first tab |
| the recorded conversation no longer exists | starts a fresh one and records it |
| no session recorded | starts a fresh one and records it |
| another agent already runs in the folder | reports it and starts nothing; `cl9 adopt` records it |
| the agent should not be there and is idle | ends it; the conversation is kept |
| the space should be closed, the agent is idle and nothing else runs in it | closes it, with the agent |
| either should go, but the agent or another tab is busy | reports what is running and closes nothing |
| misplaced | reports it |

A pane closed by hand is drift and comes back. To keep it closed, change the spec.

### 6. Rules for every resource
- Reconciling never removes what holds work or knowledge: repositories, tasks, wiki, conversations.
- Something that exists and is not in the state is never taken over silently. `doctor` names it, and
  `cl9 adopt` records it (Terraform's `import`). This replaces writing ids into the manifest by hand.
- What the spec does not declare is left as it is (ADR 0013).
- Losing `state.toml` is repairable: the uuid comes from the index by path, the rest by adopting.

### 7. Commands
Each changes the spec and reconciles at once, so spec and status never part ways:
| Command | Spec afterwards |
|---|---|
| `cl9 screen open` | the space is open; the agent as it was |
| `cl9 screen close` | the space is closed, and so the agent is not enabled |
| `cl9 agent start` | the agent is enabled, and so the space is open |
| `cl9 agent suspend` | the agent is not enabled; the space stays |
| `cl9 start` | active, space open, agent enabled |
| `cl9 suspend` | space closed, agent not enabled; still active |

- Starting resumes the recorded conversation, or starts a fresh one. What already runs is left alone.
- Closing and suspending keep the conversation. They are refused while the agent is working or blocked;
  closing also while another tab runs something (a shell at its prompt does not count). The command
  names what runs, and the spec is not changed.
- `cl9 adopt agent SESSION | tasks ID`: record an existing thing in the state.
- `activate` and `deactivate` go away: they changed the label and nothing else.
- After a reboot: `doctor --fix` over all projects. Not `start`: it would wake the suspended ones too.

## Consequences
+ One model for panes, repositories, Pages and tasks. A new resource needs a spec field, a way to read
  its status and a `fix`.
+ "Not running" is either wanted or drift, never unclear.
+ `project.toml` holds only decisions, so it can be read and reviewed.
- `doctor --fix` over all projects now opens and closes panes.
- "State" and "status" are close; the documentation has to use them strictly.
- Claude Code deletes conversations after about 30 days without use. A project suspended for longer
  starts fresh, from wiki, tasks and git log: wrap up before suspending.
- Needs standard 4. The migration splits the manifest; projects without a status become active, open
  and enabled. The status hook reads the session from `state.toml`.

## Open
- Tested: Herdr leaves a kept terminal closed after `hc kill`; it stays listed as finished until `hc rm`.
  To be tested: does an empty space disappear?
- Spaces that exist today were made by hand. The migration records the one the master is in.
- The overview command (`cl9 list`) and the future of `cl9 global` are not decided here.
