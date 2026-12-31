# cl9 principles

Status: draft, 2026-12-31. These are what the ADRs (`docs/adr/`) are measured against. A decision that breaks one says so and why.
"Must" is a rule; "should" is a direction that cannot always be met, and a departure is named where it happens.

## 1. Three ways to use cl9, none weakened by the next
cl9 is used in three ways, each complete by itself:
1. **One project**: a folder is tended to a standard.
2. **A federation on one node**: many projects, each with its master agent, on one machine.
3. **A federation across nodes**: a master node and worker nodes.

A feature for 2 must not make 1 harder, and a feature for 3 must not make 1 or 2 harder. Who uses only one project never
meets the federation; who uses one node never meets the network.

## 2. cl9 tends tools, it does not ship them
cl9 assumes the tools are installed (git, mise, direnv, `bd`, `gh`, the harness) and harmonizes their configuration so they
fit together. It is no hard dependency of a project: without cl9 the folder still works with its tools.
- `cl9 doctor` is the gardener: it shows how a project differs from the standard, and `--fix` tends it.
- An existing project that follows good practice passes `doctor` as it is. One that does not is brought into one of the
  shapes cl9 ships (the project types).
- cl9 does not package, pin or install the tools themselves (ADR 0016 §6, 0022).
- The tools cl9 itself runs (restic, nono, `bd`, `gh`, tmux, the harness) are the node's: installed globally, the way the
  node installs things (apt, a Nix profile, Homebrew, or mise's global config). A project's `mise.toml` holds only what
  the project's own work needs, never a tool for cl9.

## 3. Reuse, do not invent
Tools are used as shipped, with their own configuration, adjusted only where they must fit together. cl9 does not wrap a
harness or overlay its settings (ADR 0001: that failed in v1). Where a tool or a common practice exists, cl9 uses it instead
of a format of its own: restic for snapshots, mise for tools, plain files for secrets, git for history. What follows common
practice moves between machines and outlives cl9.

## 4. A project should be complete in its folder
Copy the folder to another machine with the standard tools, and the project bootstraps itself from it: its settings, its
tasks, its knowledge, its credentials (`secrets/`, ADR 0029). A move or a snapshot then needs little else.

This is a should: some things cannot live in the folder.
- **SSH keys** stay the user's: they reach the project through the agent's socket, or from the home, and are never copied in.
- **What a harness keeps in its own home**, such as Claude's notes and conversations, stays where the harness expects it.
- **The machine's index** knows where the project is.

Each such thing is declared by the part that uses it, and snapshots say whether it is carried, rebuilt or given again.

## 5. A project should be minimal in its folder
To be portable, the folder holds what is the project's own: its code, documents, tasks and settings. Not gigabytes.
- **Caches and what can be built again** (`.venv`, `node_modules`, downloads) are left out of snapshots, and so of moves; where a tool
  allows it they live outside the folder, in the home, where projects can share them.
- **Large datasets and immutable dependencies** live in storage (S3 or another network store) and are mounted or fetched,
  never carried.

## 6. Declared state is reconciled; a change of kind is a migration
The manifest is the target. `cl9 doctor` compares it with what is there, and `--fix` creates what is missing. `fix` can run
at any time and as often as one likes; there is no plan of changes that can go stale (ADR 0016).

Four words, used strictly (from ADR 0015):

| Term | Question | Where |
|---|---|---|
| **spec** | What should be? | the manifest; written by the owner, or a command the owner runs |
| **state** | Which real things are ours? | `.cl9/state.json`; written by cl9 only |
| **status** | What is there right now? | observed when needed, never stored |
| **drift** | Where do spec and status differ? | what `cl9 doctor` shows |

The test for a value: would the owner choose it? Then it is spec. Did cl9 get it back from creating or registering something, such as an
id? Then it is state. Can it be asked for again at any time? Then it is status, and it is not stored.

Changing what a project *is* is no reconciliation. Giving it another user or another tool (`cl9 migrate`, ADR 0027), or moving
it to another place (`cl9 export` and `cl9 import`, ADR 0031), is an explicit command of the owner's. Reconciliation never changes a
project's kind by itself.

## 7. One project, one place, one master session
A project has an identity, its uuid (ADR 0026); exactly one authoritative location, a folder on one node; and exactly one
master session. Another checkout, a git clone for example, is a copy and not the project. If two claim the uuid, that is a
conflict to resolve, never two copies kept in step (ADR 0025, 0027). Machines do not synchronize their registries.

cl9 does not cater to several people working on one project. git allows it; cl9 does not design for it.

## 8. The master agent is accountable for its project
Every project has a purpose and a master agent that is accountable for it. The master reports to the owner (the human) and
is trusted within its project:

- **It decides.** It does not ask for permission on its own turf; that is why projects are isolated and agents run without
  permission prompts where the isolation allows it. It briefs the owner on what it did; the owner asks and gives direction,
  but does not double-check the work.
- **It leads; subagents do the work.** The master works like an engineering lead: it hands out work to cheaper subagents
  (for Claude: Sonnet builds) where appropriate. **A subagent that changes files works in a worktree of its own**, never in
  the master's folder: no two writers share a working tree.
- **It answers for quality and accuracy.** In a development project the master is accountable for the codebase: it reviews,
  or has a review agent do it, and makes sure the owner's intent is met.

This brief is given to the master when its session starts, apart from the project's own files that other agents read too (#70).

## 9. Some things stay with the owner
The master's trust ends where a step cannot be undone or leaves the project's reach: making anything public, releases,
trusting code to run (`mise trust`, `direnv allow`), commands as root, deleting snapshots, changing another project. By
default nothing leaves the machine (ADR 0013, 0021, 0028).

## 10. Isolation guards against accidents, not against sabotage
Agents are trusted. What isolation protects against is a mistake: a misunderstood command, an agent that believes the project should be
deleted or a customer dropped. Its means is a small blast radius: an agent sees its own project and not the others. cl9 does not defend
against an agent that turns rogue and tries to break out, and adds no machinery for it (a second approver, rights an agent cannot write).
A safeguard is worth having when it stops an accident cheaply: a yes on the terminal before something unusual, a record of what was agreed.

### Flags every command shares
- **Infos and warnings never stop a command; errors stop it.**
- **`cl9 doctor --fix`** is the one place that repairs: it knows every policy and writes in the place the tool expects (a config
  file, an exclude file). Other commands name it instead of repairing themselves.
- **`--force`** goes through an error: the owner has seen it and wants the step done anyway.
- **`--yes`** answers the command's question on the terminal. Without a terminal, a command that needs a yes stops.

## 11. One standard, no legacy paths
There is one current standard. `cl9 doctor --fix` upgrades every project to it (ADR 0004); there is no code for older shapes.

## 12. Finish, mark and resume
A long operation, such as a migration or a snapshot, can be run again after a failure and goes on where it stopped. Across
machines nothing promises to be atomic; a step is marked so that the next try knows (ADR 0027).

## 13. Explicit paths
Every part declares the paths it uses, and gives them to its tool. No tool is left to search upward through parent folders,
so what happens to lie above a project is never taken for its own. Nested projects are not supported.
