## Why
Several projects exist only on this machine. Where a project is stored should be chosen when it is
created and noted in the manifest, and cl9 should take care of the GitHub side (ADR 0013).

## What Changes
- `cl9 init --storage git|github|none`, default `git`; recorded in `[storage] provider`.
- `github`: `init` creates a private repo as `origin` when there is none; `doctor --fix` does the same
  for a project that declares `github` later.
- `[storage] visibility` and `pages` declare the GitHub settings; `doctor --fix` applies them.
- Standard 3 with a migration that records what each project has today. It changes nothing on GitHub.

## Capabilities
### New Capabilities
- `storage`: where a project's repository lives and how cl9 manages it.
### Modified Capabilities
(none)

## Impact
`github.py` (new, via `gh`), init, doctor, steps, manifest, migration 0003, fake `gh` for tests.
