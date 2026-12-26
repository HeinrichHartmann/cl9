# ADR 0014: A project's tasks can live in Todoist

**Date**: 2026-12-26
**Status**: Accepted; built 2026-12-26
**Related**: ADR 0002 (beads), 0011 (`cl9 ui`), 0013 (storage)

## Context
beads fits agents working through dependent tasks. For everyday projects the owner wants to see, add
and tick off tasks on the phone, with reminders, also when the laptop is off.

## Decision
- `[tasks] provider = "todoist"`, chosen with `cl9 init --tasks todoist`; beads stays the default. The
  flag `--tasks` replaces `--tasks-provider`, in the style of `--storage`.
- One cl9 project is one Todoist project, recorded by id (`[tasks] project`). cl9 creates it with the
  project's name. An existing project with that name is the owner's: cl9 reports it and links to it only
  when the id is written into the manifest.
- cl9 uses Todoist's own CLI `td` with its login (keychain), as it uses `gh` and `bd`. cl9 stores no
  token. Agents use `td` too, or the Todoist MCP when they have it.
- Todoist knows only open and done. The labels `in_progress` and `blocked` are the states in between.
- cl9 only reads tasks, for the UI. It asks every 20 s while a browser is connected, because webhooks
  need a public address.
- cl9 does not move tasks between providers.

## Consequences
+ A finished, always available phone app for the tasks of projects that need one.
- No dependencies between tasks and no `bd ready`: the work loop stays with beads.
- Task texts are stored at Todoist.
- Todoist's login covers the whole account. Agents are told to stay in their project; nothing enforces it.
- Limits: 300 open tasks per project; the UI shows tasks completed in the last 90 days.
