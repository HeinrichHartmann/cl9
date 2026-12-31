## Why
Some changes of a project carry its data along: a user of its own, another machine, another task provider. Today `doctor --fix --yes` hides one of them in a repair, and the
others are done by hand (ADR 0027; issues #68, #69).

## What Changes
- `cl9 migrate WHAT TARGET`: `isolation unix-user | none --to PATH`, `location PATH | ssh://SERVER[/PATH]` (superseded by `add-snapshot-export` and removed), `tasks github`.
- One runner for all: plan, yes on a terminal, handover, stop, copy and verify, switch, start. A record in the project, so that an interrupted one goes on where it was.
- **BREAKING**: `doctor --fix --yes` no longer creates a project's user or moves the project. It names the command. It still repairs the home of a user that is set up.

## Capabilities
### New Capabilities
- `migrate`: the command, its runner, and the three migrations.
### Modified Capabilities
- `isolation`: a Unix user is set up by `cl9 migrate`.

## Impact
`migration.py` (interface and record), `migrate.py` (runner), one module for each migration; `Isolation` and `Tasks` in `parts.py`; doctor, start, registering.
`location` is removed again: see `add-snapshot-export`.

## Out of scope
Harness and wiki migrations, giving up half way, schedules, and committing the manifest (ADR 0027 §6).
