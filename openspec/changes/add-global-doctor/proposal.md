## Why
The index is the only source for "all projects" (ADR 0005 §1). Entries go stale: a folder is
deleted or its manifest removed. Today broadcast and `global ls` just show "manifest missing"
forever. ADR 0005 §7 reserves `cl9 global doctor [--fix --yes]` for index health.

## What Changes
- `cl9 global doctor`: checks the index, reading manifests but running nothing in projects: entries whose folder is
  gone, whose manifest is missing, or whose manifest uuid differs from the entry; duplicate names
  among live entries (warn). Exit 1 on errors.
- `--fix` plans, `--fix --yes` applies (ADR 0008): stale entries get a **tombstone**
  (`removed = "<iso-time>"` on the entry). The id stays taken, the entry stays in the file.
- Tombstoned entries are ignored by `broadcast`, `projects.registered()` and parent resolution;
  `global ls` shows them marked `removed`.
- Before rewriting the index it is copied to `$CL9_HOME/backups/<ts>/index.toml` (not in git).

Out of scope: `global prune` (dropping tombstones), un-removing (re-register by `doctor --fix` in
the folder gives a new id), duplicate-name repair (names are the owner's).

## Capabilities
### New Capabilities
- `global-doctor`: index health checks, tombstones, their effect on selection and listing.

### Modified Capabilities
- `project-index`: removal is now tombstoning by `global doctor --fix --yes` (its "removed by hand"
  scenario stays valid); lookups skip tombstoned entries (specified in `global-doctor`).

## Impact
`index.py` (`removed` field round-trip), `projects.py` (skip removed), new checks in a small
`global_doctor` function, `cli.py` (`global doctor`), `global ls` marking. README, ADR 0005 status.
