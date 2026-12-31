# ADR 0026: A project has a uuid and a name, and no number

**Date**: 2026-12-30
**Status**: Accepted; built
**Changed by**: 0031 §7 (a project that is gone stays in the index, stopped; only `cl9 registry forget` removes it)
**Changes**: 0005 (§1: no `id`, no `next_id`, no tombstones; §4 and §6: how projects are selected), 0015 (no `id` in the state), 0018 (`to` in the schedule)

## Context
A project has three handles: a uuid, a name and a number. The number is stored in the index and copied into the manifest. To keep it stable, removed projects stay in the
index for good. It says nothing by itself, and with several machines (0025) each would have its own 1, 2, 3.

## Decision
**The uuid is the identity. The name is for people. There is nothing else.** This is how git and Docker do it. Machines have no identity of their own: they are part of a location (0025).

| | uuid | name |
|---|---|---|
| Made | once, by cl9 | by the owner, in the manifest; at first the folder's name |
| Changes | never | whenever the owner likes |
| Used | for everything cl9 stores or sends | for display, and to say which project is meant |

### 1. Saying which project
Wherever a command takes a project, it takes **its name or the beginning of its uuid** (at least 4 characters). Upper and lower case do not matter.

```
PROJECT   UUID   AGENT   PATH
Math      b0a1   idle    ~/Projects/Math
Penny     77c2   idle    ~/Projects/Penny

cl9 broadcast -p math,penny agent start
cl9 task create "…" --to 77c2
```
- **It must fit exactly one project. Else cl9 lists what fits and does nothing.** It never picks one.
- So two projects may have the same name; then the uuid says which. An agent that gives its project another one's name causes an error, not a message to the wrong place.
- `broadcast` takes projects with `-p`. Without the option a name could be mistaken for a command. `-l key=value` and "all" stay as they are.
- Lists show 4 characters of the uuid, more where 4 are not unique. `--json` has the whole uuid.

### 2. What cl9 stores
- **The index is a set**: uuid, path, time of registration. The order means nothing. A project that is removed is deleted from it; the backup from before stays (0005 §7).
- The manifest loses `id`.
- `to` in `~/.cl9/cron.toml` is a label, `all`, or uuids in full. No names: an agent can change its project's name, and the schedule runs without anybody looking.
- cl9d's records and the addresses in the web UI use the uuid.
- Terminals are called after the name and the uuid, `math-b0a1`, so that people recognise them and they do not clash. Characters the terminal manager does not allow become `-`.

### 3. Moving over
Standard 5. Numbers stop working; there is no transition in which both are understood.

1. **The machine, once:** `cl9 global doctor --fix` rewrites cl9d's records from numbers to uuids, then the index, after a backup of both. In this order, because the index is what
   translates the numbers. cl9d has to be stopped for it, and does not start on records with numbers: it could not tell what it has sent already.
2. **Each project:** `cl9 doctor --fix` removes `id` from the manifest. The uuid is there already.

Running agents are not disturbed. Their terminals keep the old name until the next start; cl9 finds them by what the hook has noted, not by name (0024).

## Considered and rejected
- **Stored numbers, given out by one machine**: taking in another machine renumbers its projects.
- **Numbers calculated from the order of the index**: need rules for the order, for removed entries and for each node, only to stay what they were.
- **Numbers that count the rows of the last list**: an old `7` from the scrollback can mean another project by now. A name or uuid means the right one or none.
- **Unique names, enforced**: impossible to guarantee across machines, and not needed.

## Consequences
+ One rule instead of slots, tombstones and copies. Two machines can be put together without renaming or renumbering anything.
- `math` is longer than `7`. Completion in the shell can make up for that.
- `cl9 list --all` has nothing to show any more and goes away, and so does the planned `cl9 global prune`.
