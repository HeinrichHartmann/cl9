# ADR 0016: A project is made of parts, each run by a provider

**Date**: 2026-12-26
**Status**: Accepted; not built
**Builds on**: 0015 (spec, state, status, drift), 0008 (plan and `--yes`)

## Context
There is no `Project` in the code. A flat `Manifest` mixes target and state, some 30 functions take a
folder and a manifest side by side, and the choice of provider (beads or Todoist, GitHub or git) is an
`if` in `doctor`, the repairs, the UI and the generated agent context. Each new provider touches all of
them, and reconciling screens and agents would add more.

## Decision

### 1. `Project` holds the target state
```python
class Project:
    path: Path
    spec: Spec      # project.toml: the target
    state: State    # state.toml: which real things are ours (ADR 0015)

    screen: Screen; agent: Agent; tasks: Tasks; storage: Storage; wiki: Wiki; presentations: Presentations

    def plan(self) -> list[Action]: ...    # asks every part, in order
    def apply(self, plan) -> None: ...     # carries it out, stops at the first failure (ADR 0008)
```
`Project` knows no tool. It picks the provider the spec names for each part and delegates.

### 2. Each part is an interface, implemented by providers
| Part | Providers (classes) | Command |
|---|---|---|
| `Screen` | `Herdr`, `Tmux`, `NoScreen` | `cl9 screen open / close` |
| `Agent` | `ClaudeCode`, `OpenCode` | `cl9 agent start / suspend` |
| `Tasks` | `Beads`, `Todoist`, `NoTasks` | `cl9 task list` (add, do, close later) |
| `Storage` | `GitHub`, `Git`, `NoStorage` | |
| `Wiki` | `WikiFolder` (`wiki/`) | `cl9 wiki list` (create later) |
| `Presentations` | `SlidesFolder` (`slides/`) | `cl9 presentation list` |

`cl9/project.py` has `Project`, `cl9/parts.py` the interfaces, `cl9/providers/` the implementations.
`tests/unit/test_architecture.py` checks this structure and the rules below on the source.

A provider object is created for one project and holds a reference to it. Every part has:
```python
class Part(ABC):
    def __init__(self, project: Project): ...
    def status(self): ...                       # what is there now; the only method that looks
    def check(self) -> list[Finding]: ...       # drift, in words, for doctor
    def plan(self) -> list[Action]: ...         # the steps from status to spec; changes nothing
    def brief(self) -> str: ...                 # its line in the generated .cl9/AGENTS.md
```
and each interface adds its own verbs: `Screen.open/close/run/send`, `Agent.start/suspend`,
`Tasks.list/comments`, `Wiki.list`, `Presentations.list`, `Storage.publish`. Commands and the UI call these and never a tool.

### 3. Rules
- **No `if provider == …` outside the place that picks the provider.** "None" is a provider too: it has
  nothing, plans nothing and says so.
- What belongs to a tool lives in its provider: the status hook in Claude Code, undoing beads' git hooks in
  beads, visibility and Pages in GitHub.
- A provider that cannot read its status (offline, not logged in) says so and plans nothing. Unknown is not
  "missing".
- Only a provider writes its section of the state, and only after the real thing exists.
- **Order:** storage, wiki, tasks, presentations, screen, agent, and storage's `publish` at the end: the
  repository has to exist first, but goes to GitHub with what the others committed (`bd init` does). To
  take down, the reverse. An agent runs on the
  project's screen: it asks `project.screen` to run it and knows neither Herdr nor tmux.
- What makes a folder a cl9 project (manifest, index, brief, migrations) is `Project`'s own and has no provider.

### 4. `doctor` stays the command
`cl9 doctor` prints every part's `check`, `--fix` prints `project.plan()`, `--yes` runs `project.apply()`.
`cl9 plan` and `cl9 apply` may replace it later.

## Consequences
+ A new provider is one class; a new part is one interface and one line in `Project`.
+ Commands, UI, `doctor` and the agent context cannot disagree: they ask the same object.
+ Reconciling can be tested per provider, with a fake tool, as today.
- A large change to working code, so in steps, each its own pull request:
  1. `Project`, the interfaces and the providers from today's code. No change in behaviour; the tests stay as they are.
  2. `state.toml` (standard 4).
  3. Screen and agent are reconciled; `screen`, `agent`, `start`, `suspend` and `adopt`.
