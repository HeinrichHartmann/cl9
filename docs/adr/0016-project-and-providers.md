# ADR 0016: A project is made of parts, each run by a provider

**Date**: 2026-12-26
**Status**: Accepted; step 1 built, 2026-12-26
**Builds on**: 0015 (spec, state, status, drift). **Changes**: 0008 (there is no plan of actions; a `diff` instead)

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

    def diff(self) -> list[Difference]: ...   # what makes it a cl9 project, then every part's diff, in this order
    def fix(self) -> None: ...                # every part's fix, in this order; stops at the first failure
```
`Project` knows no tool. It is the factory: a table from the spec's value to a class is the only place that
chooses a provider.

### 2. Every provider MUST have `diff`, `fix` and `help`
```python
class Difference:
    severity: str       # error | warn | info
    text: str           # "my-app is private, the manifest says public"

class Part(ABC):
    def __init__(self, project): ...
    def diff(self) -> list[Difference]: ...   # looks and compares with the spec; changes nothing
    def fix(self) -> None: ...                # creates the target state
    def help(self) -> str: ...                # how agents work with it, for the generated .cl9/AGENTS.md
```
- `fix` looks for itself and does what is missing; it gets nothing from `diff`. There is no plan, no list of
  prepared changes that could be outdated when it is carried out.
- `fix` can be run at any time and as often as you like. When there is nothing to do, it does nothing.
- What `fix` cannot or must not do stays in the `diff` ("4 commits not pushed"). After `fix`, `diff` shows what is left.
- `fix` prints what it does, and raises when it fails.

### 3. What a part has besides
| Part | Besides `diff`, `fix`, `help` | Providers |
|---|---|---|
| `Storage` | `changes(*paths)`: what is not saved yet; None: no history, so no answer. `check()`: fails when it cannot be set up here, before anything is written | `Fs`, `Git`, `GitHub` |
| `Isolation` | `argv(command)`, `inside()`, `pending()`, `apply()`, `trusts_env()` (ADR 0021), `moves()`, `leave(to)`, `bound()` (ADR 0027) | `Nono`, `UnixUser`, `NoIsolation` |
| `Secrets` | `names()`, `argv(command)`, `get(name)`, `set(name, value)` (ADR 0029) | `Envdir`, `NoSecrets` |
| `Environment` | `has(program)`, `ready()`, `vars()`, `argv(command)`, `supply(command)`, `run(command)` | `Direnv`; with standard 4 also `Mise`, `NoEnvironment` (§6) |
| `Wiki` | `list()`, `get(id)` | `WikiFolder` |
| `Tasks` | `list()`, `get(id)`, `comments(id)`, `create(title, text, sender, public)` | `GitHubIssues`, `Beads`, `Todoist`, `Linear`, `NoTasks` |
| `Presentations` | `list()`, `get(id)` | `SlidesFolder` |
| `Screen` | `run(command)`, `send(terminal, text)`, `close(terminal)`, `terminals()` (ADR 0027); step 3: `open()` | `Herdr`, `Tmux`, `NoScreen` |
| `Snapshot` | `create(paths, exclude, agree)`, `list()`, `restore(id, target)`, `check()`, `drop(id)`, `run(args)` (ADR 0028, 0031; was `Backup`) | `Restic`, `NoSnapshot` |
| `Agent` | `status()`, `start()`, `command()`, `memory()` (ADR 0027); step 3: `suspend()` | `ClaudeCode`, `OpenCode` |

This list is exact. A further public method is a decision, made here and in the architecture test; what a
provider needs for itself is private (`_name`).

**Tasks, wiki and presentations: `list` is lean, `get` is whole.** A list never carries content.
```python
class TaskRow:                     id, title, status, priority, labels, updated
class Task(TaskRow):               description, created, closed, depends_on, …

class PageRow:                     id, title, type, tags, updated          # id: the path below wiki/, without .md
class Page(PageRow):               markdown, backlinks, …

class PresentationRow:             id, title, date, count                  # id: the folder below slides/
class Presentation(PresentationRow):  slides, …
```
- `get` and `comments` raise `KeyError` for an id the project does not have, also when the tool knows it from
  elsewhere (Todoist and Linear answer for the whole account).
- `updated` changes with the item. The live UI compares two lists and gets only what changed.
- `list` may be called every second; a provider keeps its last answer until something changed, and finds that out
  cheaply (file times, beads' database state, for Todoist and Linear at most every 20 s).
- The commands expose only `list`: `cl9 task list`, `cl9 wiki list`, `cl9 presentation list`; and `cl9 task create`, because an
  agent may leave a task for another project without knowing its provider (ADR 0019).

### 4. Who may know what
- **Nobody asks which provider it is.** No comparison with a provider's name, no `isinstance`.
- **Only the provider knows its tool**, and processes start in one file, `providers/process.py`, which only
  providers use. git is a tool, of the storage.
- **cl9 does not start cl9.** A command is a function of a project, defined once and registered twice: for the
  current project, and under `broadcast` for each selected one.
- One exception: `providers/launchd.py` keeps `cl9d` running (ADR 0018). There is one daemon for all projects, so it is no part
  of a `Project`, and `cl9 daemon` calls it directly.
- "None" is a provider too: it has nothing, differs in nothing and fixes nothing.
- Unknown is not missing: a provider that cannot look (offline, not logged in) says so, and `fix` leaves it alone.
- A provider reaches other parts only through `self.project`. The agent runs on `project.screen` and knows
  neither Herdr nor tmux.
- Storage guarantees that `project.path` is a real local folder, a plain `Path`. A remote store would mount or sync it.
- cl9 does not commit or push for the agent. A new GitHub repository gets the commits there are.
- What makes a folder a cl9 project (manifest, index, brief, migrations) is `Project`'s own and has no provider.

`cl9/project.py` has `Project`, `cl9/parts.py` the interfaces, `cl9/providers/` the implementations.
`tests/unit/test_architecture.py` and `test_broadcast_commands.py` check all this on the source and on the
command objects.

### 5. `doctor` stays the command
`cl9 doctor` prints `project.diff()`. `--fix` runs `project.fix()` and prints what is left.
`init` is a new spec and a `fix`; its `--dry-run` is the `diff`.

### 6. The environment: mise, direnv or none
Decided 2026-12-26, to be built with standard 4. The spec names the provider, `[environment] provider = "mise" | "direnv" | "none"`;
cl9 does not guess it from the files.

| Provider | Variables from | `diff` | `fix` |
|---|---|---|---|
| `Mise` | `mise env`, `mise exec` | mise missing, config not trusted, tools of the project not installed | `mise install` |
| `Direnv` | `direnv export`, `direnv exec` (flakes: `use flake`) | direnv missing, `.envrc` missing or blocked | nothing |
| `NoEnvironment` | cl9's own | nothing | nothing |

- `mise` is the default of `init`: tools and variables in one file, native installs, no Nix needed. The migration writes `direnv`
  where there is an `.envrc`, else `mise` where there is a `mise.toml`, else `none`.
- Exactly one applies. A file of the other one is not loaded, and `diff` says so. The shell hooks load both on `cd`, so without
  that hint something works by hand and fails for the agent.
- Trusting a config (`mise trust`, `direnv allow`) lets its code run: the owner's decision, never `fix`'s.
- When the environment cannot be loaded, nothing runs in another one: not the user's command, and not `bd`, `gh` or `td` either,
  which could be logged in to the wrong account.
- `[tools] cli` goes away; no project uses it, and `mise.toml` says it better.
- **cl9 does not package its own tools.** `bd`, `gh`, `td`, `git`, `hc`, mise and direnv come from the machine; a provider
  reports the one it misses. Pinned versions owned by cl9 were considered (own mise config and lock file, links in
  `~/.cl9/bin` first on the `PATH`) and left out for now. A cl9 file among the mise configs would not do: the project's and
  the owner's own files win over it.

## Consequences
+ A new provider is one class; a new part is one interface and one line in `Project`.
+ Commands, UI, `doctor` and the agent context cannot disagree: they ask the same object.
+ Reconciling can be tested per provider, with a fake tool, as today.
- A large change to working code, so in steps, each its own pull request:
  1. `Project`, the interfaces and the providers from today's code; `broadcast` by function call. Behaviour stays, except
     that `doctor` lists differences instead of findings and planned actions, and cl9 no longer undoes git hooks
     that beads installed (`bd init` runs with `--skip-hooks`).
  2. `state.toml` and the environment providers (standard 4).
  3. Screen and agent are reconciled; `screen`, `agent`, `start`, `suspend` and `adopt`.
