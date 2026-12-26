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

### 1. `Project` holds the target and has the parts
```python
class Project:
    path: Path      # a real local folder
    spec: Spec      # project.toml: the target
    state: State    # state.toml: which real things are ours (ADR 0015; from step 2 on)

    storage; environment; wiki; tasks; presentations; screen; agent     # one provider object each

    def plan(self) -> list[Step]: ...       # what makes it a cl9 project, then every part's plan, in this order
    def apply(self, steps) -> None: ...     # every part's apply, in this order; stops at the first failure
```
`Project` knows no tool. It is the factory: a table from the spec's value to a class is the only place that
chooses a provider.

### 2. Every provider MUST have `plan`, `apply` and `help`
```python
class Step:
    part: str                       # "tasks"
    what: str                       # what differs: "no Todoist project recorded"
    severity: str                   # error | warn | info | ok
    fix: str                        # what will be done, or what the user can do
    do: Callable[[], None] | None   # None: cl9 cannot or must not fix it

class Part(ABC):
    def __init__(self, project): ...
    @abstractmethod
    def plan(self) -> list[Step]: ...       # looks, compares with the spec, changes nothing
    def apply(self, steps) -> None: ...     # carries out its steps; written once, here
    @abstractmethod
    def help(self) -> str: ...              # how agents work with it, for the generated .cl9/AGENTS.md
```
Problem and repair are one thing, a `Step`, so they cannot drift apart. There is no separate check or status.

### 3. What a part has besides
| Part | Besides `plan`, `apply`, `help` | Providers |
|---|---|---|
| `Storage` | `changes(*paths)`: what is not saved yet; None: no history, so no answer | `Fs`, `Git`, `GitHub` |
| `Environment` | `vars()`, `argv(command)`, `run(command)` | `Direnv` |
| `Wiki` | `list()` | `WikiFolder` |
| `Tasks` | `list()` | `Beads`, `Todoist`, `NoTasks` |
| `Presentations` | `list()` | `SlidesFolder` |
| `Screen` | `run(command)`, `send(terminal, text)`; step 3: `open()`, `close()` | `Herdr`, `Tmux`, `NoScreen` |
| `Agent` | `status()`, `start()`, `command()`; step 3: `suspend()` | `ClaudeCode`, `OpenCode` |

This list is exact. A further public method is a decision, made here and in the architecture test; what a
provider needs for itself is private (`_name`).

**Tasks, wiki and presentations have `list` and nothing else**, and so do their commands. `list` returns
objects that carry all the web UI shows, so nothing goes around the class:
```python
class Task:          id, title, status, priority, description, labels, created, updated, closed, …;  comments()
class Page:          path, title, updated, type, tags, markdown, backlinks
class Presentation:  path, title, date, slides
```
- `Task.comments()` asks the tool when it is called: comments cost one call per task.
- `list` may be called every second: a provider returns the same list object until something has changed, and
  finds that out cheaply (file times, beads' database state, for Todoist at most every 20 s). That is all the
  live UI needs.

### 4. Who may know what
- **Nobody asks which provider it is.** No comparison with a provider's name, no `isinstance`.
- **Only the provider knows its tool**, and processes start in one file, `providers/process.py`, which only
  providers use. git is a tool, of the storage.
- **cl9 does not start cl9.** A command is a function of a project, defined once and registered twice: for the
  current project, and under `broadcast` for each selected one.
- "None" is a provider too: it has nothing, plans nothing and says so.
- Unknown is not missing: a provider that cannot look (offline, not logged in) says so and offers no repair.
- A provider reaches other parts only through `self.project`. The agent runs on `project.screen` and knows
  neither Herdr nor tmux.
- Storage guarantees that `project.path` is a real local folder, a plain `Path`. A remote store would mount or sync it.
- cl9 does not commit or push for the agent. A new GitHub repository gets the commits there are.
- What makes a folder a cl9 project (manifest, index, brief, migrations) is `Project`'s own and has no provider.

`cl9/project.py` has `Project`, `cl9/parts.py` the interfaces, `cl9/providers/` the implementations.
`tests/unit/test_architecture.py` and `test_broadcast_commands.py` check all this on the source and on the
command objects.

### 5. `doctor` stays the command
`cl9 doctor` prints `project.plan()`, `--fix` only the steps cl9 can do, `--yes` runs `project.apply()`.
`cl9 plan` and `cl9 apply` may replace it later.

## Consequences
+ A new provider is one class; a new part is one interface and one line in `Project`.
+ Commands, UI, `doctor` and the agent context cannot disagree: they ask the same object.
+ Reconciling can be tested per provider, with a fake tool, as today.
- A large change to working code, so in steps, each its own pull request:
  1. `Project`, the interfaces and the providers from today's code; `broadcast` by function call. Behaviour stays, except
     that `doctor` words problem and repair together, and cl9 no longer undoes git hooks that beads installed
     (`bd init` runs with `--skip-hooks`).
  2. `state.toml` (standard 4).
  3. Screen and agent are reconciled; `screen`, `agent`, `start`, `suspend` and `adopt`.
