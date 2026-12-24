## Why
ADR 0005 step 1: every command is written once for one project, and one generic `broadcast`
runs it across the portfolio. Nothing cross-project exists yet except `ls`, which is a
one-off "global twin". This change adds the broadcast path and the first two local commands it
needs (`info`, `run`), plus labels so selections mean something. It is the base for `start`
(reboot restore) and `send`/`msg` (fan-out).

## What Changes
- **Labels**: manifest `[labels]` table, free-form `key = value` strings. `status` (active /
  inactive) is a label. `type` stays a manifest field for now and is also selectable as a label
  (`-l type=…` matches the field); moving it is a later migration.
- **`cl9 info [--json]`**: one line for this project (id, name, type, labels, standard, path).
- **`cl9 run -- <cmd…>`**: run a command in this project's folder and environment
  (`direnv exec` when there is an `.envrc`); exit code passes through.
- **`cl9 broadcast [IDS] [-l key=value] [--yes] [--keep-going] [--json] <cmd> [args]`**: resolve
  targets from the index, print them, confirm once, run `cl9 <cmd> [args]` in each, prefix output,
  summary ok / failed / skipped; `--json` aggregates.
- **`cl9 global ls`**: the index as stored, without running anything in projects.
- **BREAKING**: `cl9 ls` is removed; use `cl9 broadcast info` (live) or `cl9 global ls` (index).
  `ls --check` becomes `cl9 broadcast doctor`.
- `cl9 doctor --json` (findings as JSON) so `broadcast --json doctor` works.
- Read-only commands (`info`, `doctor` without `--fix`) run without confirmation and keep going
  past failures; everything else confirms and stops at the first failure.

Prerequisite for add-screen-config.

Out of scope: `start`, `send`, `msg`, status hook, `[screen]` fields, `run`'s `--force` guard
against a working master agent (needs the status hook), `cl9 label`, `global doctor`, other
selector forms.

## Capabilities
### New Capabilities
- `broadcast`: target selection, confirmation, per-project execution, output, summary, JSON.
- `project-labels`: manifest labels, `info`, `run`, `global ls`.

### Modified Capabilities
- `global-state`: when `CL9_BIN` is unset, cl9 calls back into itself as `<python> -m cl9`
  (the running build), not `cl9` from PATH.

## Impact
`src/cl9/cli.py` (new commands, `ls` removed), new `src/cl9/broadcast.py`, `manifest.py`
(labels), README, design.md §10, skill text mentioning `ls`, e2e tests on the playground portfolio.
