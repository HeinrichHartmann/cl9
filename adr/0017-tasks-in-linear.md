# ADR 0017: A project's tasks can live in Linear

**Date**: 2026-12-27
**Status**: Accepted; built 2026-12-27. Tried with the real `linear` 4.3.1 against a local server, not yet against a real workspace
**Related**: ADR 0002 (beads), 0014 (Todoist), 0016 (providers)

## Context
The owner wants Linear as a place for a project's tasks, next to beads and Todoist. Linear has what Todoist
lacks: statuses, dependencies between tasks, and other people working on the same list.

## Decision
As for Todoist (ADR 0014): cl9 reads the tasks for the UI and `cl9 task list`, agents change them with the
provider's CLI. What is particular to Linear:

- `[tasks] provider = "linear"`, chosen with `cl9 init --tasks linear`.
- One cl9 project is one Linear **project**, not a team: a team is a group of people with its own workflow.
  It is recorded by the id at the end of its URL.
- Linear has no CLI of its own. cl9 uses [`linear` by schpet](https://github.com/schpet/linear-cli)
  (ISC licence) with its login in the keychain; cl9 stores no key.
- cl9 calls only `linear api`, which sends a GraphQL query, and `linear team id`. So it depends on Linear's
  own interface; if the CLI is abandoned, only the way to send a query has to be replaced.
- A Linear project belongs to a team. With one team in the workspace cl9 takes it; with several, the owner
  names one in `.linear.toml`, the CLI's own setting. The same file can name the workspace when there are
  several logins. cl9 gets no settings of its own for either.
- Status comes from the *type* of Linear's status, since the names are each team's own: `started` is in
  progress; completed, canceled and duplicate are closed. An open task with an open blocker is blocked, the
  rule beads has. Priorities: urgent to low are P0 to P3, none is P4.
- While a browser is connected cl9 asks every 20 s when each task was last changed, and reads the tasks
  only when that differs, or after 5 minutes. This keeps it well below Linear's hourly limits.

## Consequences
+ Agent and people work on one list, with dependencies between tasks.
- No `bd ready`: the work loop stays with beads.
- A third-party CLI holds a login to the whole workspace. Agents are told to stay in their project; nothing
  enforces it.
- Task texts are stored at Linear, and others may write them: to an agent they are input, not orders.
- The UI shows tasks closed in the last 90 days, and at most 20 labels and 20 relations of a task.
