# Design

## Shape
```
cli.py  ->  migrate.py (runner, table of migrations)  ->  migration.py (Migration, Record)
                       |-> migrate_isolation.py   -> project.isolation
                       |-> migrate_tasks.py       -> project.tasks
                       '-> migrate_location.py    -> both ends of a move (superseded, removed)
```
The rules of ADR 0016 hold: a migration works with the parts of a project and never asks which provider they have. `migrations/` are the upgrades of the standard (0004), something else.

## Runner (`migrate.run`)
1. Find the migration by `WHAT` and `TARGET`; refuse with a list of what exists.
2. An unfinished other migration, or a project that has moved away: refuse.
3. `plan()`: lines to show. PartError: it cannot be done. No lines: nothing to do.
4. Refuse when called by the project's own agent, or when that is busy or blocked, unless `--force`.
5. Ask. `cl9` started as root is a yes (0021 §3); without a terminal nothing happens.
6. If a new conversation will begin and the agent runs: ask it for `.cl9/handover.md` and wait for its reply (10 min; `--no-handover` skips it). No reply: stop here, nothing changed.
7. Stop the agent. Write the record.
8. `carry()`, `switch()`. Remove the record, `fix()` the project, start the agent if it ran before.

`carry()` and `switch()` look at what is there already, so that a second run goes on. The handover needs no message after the start: the generated `.cl9/AGENTS.md` tells every
agent to read `.cl9/handover.md` first when it exists.

## Record: `.cl9/migration.json`
What, target, whether the agent ran, whether the project has moved away, and `done` for the migration's own progress. While it is there, `doctor` reports it, the agent does not
start, and a project that has moved away is not registered again.

## Isolation
- `Isolation` gets `moves()`: is what is pending a move, so `cl9 migrate`'s? And `leave(to)`: like `pending`, for the way back; `apply` then does it.
- `doctor --fix --yes` refuses with the command when `moves()`.

## Tasks
- `Tasks` gets `list(everything)`: all there ever were, or PartError; `check_take(tasks)`: what would become of them; and `take(tasks, done, note, public)`: create these tasks with their comments, labels, state, priority and dependencies. `done` maps old to new ids; `note(old, new)` is
  called after each one and saves it. Providers that cannot say so with PartError.
- Each new issue names its old id in a last line. Before creating, those lines are looked for, so that a crash between creating and noting makes no duplicate.
- Public repository: the plan says how many tickets everybody could read, and `--public` is needed as well as the yes.
- Verified before the switch: number, titles, state, number of comments. The switch is the manifest.

## Location
**Superseded by `add-snapshot-export` (ADR 0031 §5): `cl9 migrate location`, `migrate_location.py`, `moving.py` and `tree.py` are removed. A move
is `cl9 export` and `cl9 import`. The section is kept for the record.**

- The flow is `migrate_location.py`, what a machine does at its end is `moving.py`, the files and the tar stream are `tree.py`. It does not use the runner of the other
  migrations: the source need not be a folder here.
- The parts are asked through `Part.tools` (host programs and their versions), `Isolation.bound` (why the folder cannot be taken elsewhere) and `Agent.memory`.
- The machine the command is typed on notes a begun move in `state/moving.json`, so that `-p` finds the source between the two registry entries.
- Two ends, one interface: facts, hold, listing, pack, release, finish, give_up; look, mark, unmark, unpack, staged, check, rename, register, start. The local end calls functions; the other end runs the hidden command `cl9 --local _end …` there
  through `providers/ssh.py`. Files go as a tar stream through the machine the command is typed on.
- Unpacked into a folder beside the target (`.NAME.cl9-moving`), verified against a list of checksums, then renamed.
- The number of tasks is asked at the target before the switch: this also shows an incompatible tool.
- A project with a user of its own is read as that user, arrives in the operator's `~/.cl9/moving/`, and gets its user there with `cl9 migrate isolation unix-user` over `ssh -t`.
- Left out: `node_modules`, `.venv`, `__pycache__`, `.cl9/master.pid`, `.cl9/migration.json`. The plan names those that exist.
- Order at the switch: source marked as moved and out of its index, target registered, agent started.
- Each move has a random id: in `state/moving.json` where it is typed, in both records, and in a mark in the outer folder of the unfinished copy (written first,
  removed last). The mark also has an id of the copy; `register` takes only the copy that was verified. Where the command is typed, a lock per project uuid.
- What counts is that the move finishes. That an agent never runs in two places is not guaranteed against every timing: the marks, their order and the move id cover what
  happens in practice, and the rest is visible and resumed.
- A broken connection is tried again after growing pauses, once the owner has agreed. `release` compares names, modes, sizes, mtimes and ctimes (ns) with those at the last
  listing and names what differs; then it is copied again.
- A step of a broken run may still be going. A `hold` stamps the record with its own name and changes or removes it only while that is there and nothing is switched.
- An agent cl9 does not see (OpenCode, or one that has not reported) is found by its terminal (`Screen.terminals`): the plan names it and `hold` closes it.
- A start that a move overtook is caught in the agent provider, which asks `migration.hindrance` before it launches and once more after it.
- "In migration" is `Record.unfinished`. It is said where a project is picked (`broadcast.here`), and shown from the record in the folder and from `state/moving.json`.
  `_look` has a field `migration` for projects elsewhere.
- Lost `state/moving.json`: before the switch `--give-up` in the source ends the move; after it there is no command to finish it.
