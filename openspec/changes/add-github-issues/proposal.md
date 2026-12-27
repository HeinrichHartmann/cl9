# Tasks as GitHub issues, and leaving a task for another project

## Why
ADR 0019: a project's task list has to be an inbox others can write to, and has to be there when the project is checked
out elsewhere. For projects on GitHub that is the issues of their repository. An agent that needs something from
another project must not change that project; until now it could only interrupt its agent with a message.

## What Changes
- Task provider `github`: the issues of the project's repository in the UI and in `cl9 task list`; agents change them with `gh`.
- It is what `cl9 init --storage github` takes when `--tasks` is not given.
- `cl9 task create TITLE [--to PROJECT]` adds a task to this project, or leaves one for another, in GitHub issues or beads.

## Impact
- `Tasks` gets a fourth method, `create` (ADR 0016 §3).
- Existing projects keep their provider. Moving their tasks is the script of ADR 0019, a change of its own.
