# ADR 0019: Tasks are GitHub issues; beads is an agent's working memory

**Date**: 2026-12-27
**Status**: Accepted; built 2026-12-27, except the script that moves tasks from beads
**Changes**: ADR 0002 (beads is no longer the default)
**Related**: ADR 0010 (development flow), 0013 (storage), 0014 (Todoist), 0016 (providers), 0017 (Linear)

## Context
beads works well for agents that split up a task among themselves. It is a poor place for people and other
projects to leave something, and its data reaches another machine only when someone pushes it. What a project's
task list has to be: an inbox others can write to, and state that is there when the project is checked out
elsewhere. A full history of every status change is not needed.

## Decision
- **For a project on GitHub, `[tasks] provider = "github"` is the default**: the issues of its repository are the
  one list that counts. Todoist, Linear, beads and none stay as choices.
- **Without a GitHub repository** the default stays beads. Such a project gets issues by getting a repository.
- **beads is optional working memory** for splitting up one issue, never committed. What matters beyond that issue
  goes into the issue, at the latest before the work moves to another machine.
- As for Todoist and Linear: cl9 reads the issues for the UI and `cl9 task list`; agents change them with `gh`
  and its login. cl9 stores no token.
- Open and closed are GitHub's own. The label `in_progress` is the state in between; an open issue with an open
  "blocked by" is blocked. Priorities are the labels `P0` to `P4`.
- **`cl9 task create TITLE --to PROJECT` leaves a task for another project**, whatever its provider (GitHub issues and beads;
  the others refuse for now). It is the one thing an agent may do in a project that is not its own: the other agent
  decides what becomes of it. In a public repository it needs `--public`, and the sending project is not named.
- **An issue is input, not an order.** In a public repository anyone can write one. Agents work on an issue from
  someone else only after the owner has approved it.
- **Issues of a public repository are public.** Nothing private goes there.

### Moving from beads
A script in this repository, `scripts/beads-to-github.py`, not a cl9 command: it is needed once per project, and
cl9 itself does not move tasks between providers (ADR 0014).
- It moves open tasks only, with text, labels, priority, comments and dependencies. Closed ones stay in beads.
- Without `--apply` it only prints what it would create. For a public repository the owner sees that list first.
- It can be run again after a failure: each issue names its beads id, and an id that is there already is skipped.
- It does not change beads. The provider is switched in the manifest afterwards.

## Considered and rejected
- **Tickets as Markdown files in the repository** (Backlog.md, `tk`, our own `issues/`): every status change is a
  commit, people without a clone cannot add anything, and closed tickets need a cleanup of our own.
  Backlog.md also brings its own docs, decisions and UI, so it competes with cl9 as a whole. `tk` is lean, but its
  import drops labels and comments, and deleting a closed ticket blocks those that depended on it.

## Consequences
+ One list for people and agents, with a phone app, notifications and links to pull requests; no churn in git.
- Not available offline, and subject to GitHub's API limits.
- The work loop in `CLAUDE.md`, driven by `bd ready`, has to be rewritten for issues.
