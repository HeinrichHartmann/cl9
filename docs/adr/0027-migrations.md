# ADR 0027: `cl9 migrate`: changes that carry a project's data along

**Date**: 2026-12-30
**Status**: Accepted: the idea, the form of the command, isolation and tasks. §4 (`migrate location`) is superseded by ADR 0031 §5: a move is `cl9 export` and `cl9 import`, and the command is removed. Section 6 is a proposal (secrets are in snapshots now, 0031 §6). Being built: `openspec/changes/add-migrate`
**Changes**: 0021 and 0022 (`unix-user` is set up by `cl9 migrate`, no longer by `doctor --fix --yes`), 0016 (`doctor` names a migration instead of repairing)
**Builds on**: 0004 (tasks are lossless), 0015 (spec, state, status), 0024 (the conversation is replaceable), 0025 (the registry), 0026 (the uuid is the identity)
**Related**: issues #68 (providers), #69 (location), #71 (recovery), #70 (the master's brief); bead cl9-45k

## Context
Some changes of the manifest are more than a setting. With another task provider the tickets have to come along; with a user of its own the whole project moves; on another
machine as well. `doctor` makes a project what its manifest says, and that is right for a missing file or hook. Here it would find an empty new place and call it done, or move
a project as part of a repair. Setting up `unix-user` already is such a move, hidden in `doctor --fix --yes`.

## The idea
**The project is durable, its place and its providers can change, and the conversation is replaceable.**

**`doctor` repairs what is set up. `migrate` changes where or how a project lives.** If something has to be carried from the old to the new, it is a migration.

(The numbered steps from one standard of cl9 to the next (0004) are something else. They stay in `doctor --fix`, and we call them upgrades.)

## Decision

### 1. One command: `cl9 migrate WHAT TARGET`
```
cl9 migrate isolation unix-user
cl9 migrate location  ssh://server/~/Projects/math    # or a local path
cl9 migrate tasks     github
```
- WHAT is the name of the part in the manifest; `location` is the one thing that is not in it, because the index has it.
- Each migration is written for one pair. cl9 refuses the pairs it does not know, and says which there are.
- **The owner decides.** It shows its plan and asks. Without a terminal it changes nothing. So there is no `cl9 broadcast migrate`: each plan needs a yes of its own.
- A change that carries nothing along needs no migration: `isolation` from `none` to `nono` stays an edit of the manifest and `doctor --fix`.
- **Whoever edits `[isolation]` in the manifest instead** gets a difference from `doctor`, with the command that does it. (For another task provider `doctor` cannot tell: old
  tickets stay after a migration too.) `doctor` does not do it, with no option. As today, an agent does not start
  without the isolation its manifest asks for.

### 2. Every migration goes the same way
1. **Plan**: what moves, what does not, what cannot be represented at the target, which commands need root. The target is checked first. Then ask.
2. **Mark**: directly after the yes, and before anything else, the project gets the status "in migration" (`.cl9/migration.json`: what, target, since when), for a move at both ends.
3. **Handover**, if the agent will begin a new conversation: it gets a message, writes down what is in work, and replies. Then it is stopped. A busy or blocked agent is not
   interrupted unless the owner says so.
4. **Copy**, then **verify** against the source.
5. **Switch**: the manifest or the index. This is one small step and comes last; before it, the project is what it was.
6. **Start** the agent. The handover is `.cl9/handover.md`, and the generated brief tells every agent to read it first, so nothing has to be typed into the new session.
7. **Clean up**: the mark is removed last, when all is done.

- **While a project is in migration, cl9 warns**: every command about it says so, with the command that goes on, and `cl9 list` shows it as its status. Its agent does not start.
- **The source stays** until the owner deletes it. Only a rename on the same disk has no source left.
- **It can be run again** after a failure and goes on where it was, without making anything twice.
- Nothing is lost in silence: what is not carried over is in the plan.

### 3. `isolation unix-user`
What `doctor --fix --yes` does today (0021 §3, 0022 §3): the user, the folder into its home, the ACLs, the sudo rule, the home filled, the index. The same checks refuse the same cases.
`doctor` goes on repairing a project that has its user already, such as a missing file in the home.

The way back is `cl9 migrate isolation none --to PATH`. The user is not deleted.

### 4. `location`
**Superseded by ADR 0031 §5 and removed.** Kept for the record.

- **Target**: a location (0025): `ssh://SERVER/PATH`, or a path on the machine the command is typed on. A project with a user of its own lives in that
  user's home, so `ssh://SERVER` is enough for it, and a path is refused. (Not built: such a project is refused for now. `isolation none --to PATH` first, then the move.)
- **It runs where it is typed**, also with `-p`, unlike other commands (0025 §3). The server cannot reach the laptop, but the laptop reaches both: so it fetches as well as sends,
  and between two other machines the files pass through it.

| Comes along | Does not |
|---|---|
| the folder, with uncommitted work, local tickets and secrets | logins, keys, passphrases |
| what the agent noted for itself about the project | the conversation; the handover replaces it |
| uuid and name | process state, and what can be built again, such as `node_modules` and `.venv` |

- **On the target**: the plan checks for the programs the parts need, compatible versions of tools with a database (`bd`), and whether the isolation works there. If it does not,
  cl9 refuses; it never arrives with less isolation. A user of its own is made there with the steps of section 3.
- **A move has an id**, made where the command is typed. Both ends keep it, and every step refuses another one: the same path means another place on another machine. So a move goes on
  only where it was typed, and a source that has been switched over is never copied again.
- **It can be given up** with `cl9 migrate location --give-up`, as long as the source has not been switched over. The unfinished copy stays, and cl9 says where it is.
- **The target does only what the plan said**: the plan shows the isolation and the commands from the manifest that will run there. What is in the folder runs as the user once it is
  set up, so moving a project from a machine means trusting that machine.
- **It has to finish.** A broken connection is tried again, and what changed during the copy is copied again. If the move cannot finish all the same, both ends are still
  marked as in migration (§2), and the same command resumes it.
- **Two agents are made unlikely, not impossible.** The source is marked before the copy; at the switch it leaves the index and its mark says where the project went; then the target
  registers it, and only then its agent starts. No order of steps on two machines can promise more. If a uuid is in two places in the end, `cl9 list` reports the conflict.
  `doctor` does not register a marked folder again.
- A schedule that names the project by uuid does not come along (0025 §5). The plan says so.

### 5. `tasks`
First beads to GitHub issues. Titles, texts, comments, labels, state and dependencies are carried over, with a map from old to new ids, so that a second run makes no duplicates. It is
verified by number and content before the manifest is switched; the old store stays.

The parts stay apart (0016). The old provider gives all tasks there ever were (`list(everything)`), and refuses if it cannot promise that. The new one says what it would make of them
(`check_take`) and creates them (`take`). Every issue ends with its old id. What GitHub has no field for is written into the text, or named in the plan. Names after an `@` are broken
up, so that nobody is notified.

**Tickets of a public repository are public.** They may name private things and were never meant to be read. The plan says how many would be published, and that needs a yes of its own.

### 6. What is needed to rebuild a project (proposal)
A move with a working source is the easy case. If the machine is lost, only what lies elsewhere is left.

| | Where | |
|---|---|---|
| Code, wiki, handover | the repository | durable if pushed |
| Settings: the manifest, the master's brief (#70) | the repository; today all of `.cl9/` is ignored | to be committed |
| uuid, conversation, ids of outside resources | `.cl9/state.json` | local; the uuid is also in the index, which needs a backup |
| Tickets | the provider: GitHub is elsewhere already, beads is not | needs a backup |
| Secrets | files in its folder, not in the backup | given again; the backup knows their names (0028, 0029) |
| Logins | nowhere | made again |

**The uuid does not go into the repository**: every clone would claim to be the same project. So it moves from the manifest to the state before the manifest is committed.
A manifest in a public repository also shows names and the parent; whether it is committed is the owner's choice for each project.

## Considered and rejected
- **`doctor --fix --yes` does it all**: a repair over many projects must be harmless, and a move is not.
- **A command for each case (`to-user-project`, `to-location`)**: a new word every time, and none for the way back.
- **Moving the running process or its conversation**: tied to one program, its version and its paths. A handover works with any.
- **Synchronizing two copies**: needs an answer to which one is right. One home needs none.
- **A general framework for migrations**: two or three cases first.

## Consequences
+ `doctor` becomes harmless with every option, except for the commands it shows as root.
+ Moving a project is one command, and an interrupted one can be finished.
- Each pair has to be written and tested.
- A new conversation knows only what the handover, the wiki and the tickets say.

## Steps
1. The registry (0025, step 1).
2. `migrate isolation`: mostly existing code, moved out of `doctor`.
3. `migrate location`.
4. `migrate tasks github`.

## Open
- Giving up a migration that stopped halfway, before the switch: an option, or by hand.
- Section 6. The harness (`migrate agent`) and the wiki: when somebody needs them.
