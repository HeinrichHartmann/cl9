## Decisions
- **Tombstone, not delete**: keeps "ids are never reused" checkable from the file alone and lets
  the owner see what was removed; pruning is a later, explicit command.
- **Index backup**: the index lives outside any git repo, so ADR 0008's git safety net does not
  cover it; one copy per `--yes` run under `$CL9_HOME/backups/`, only when something changes. This
  is the second backup exception next to the manifest (ADR 0008 updated).
- **Checks reuse `projects.registered()`**, which skips tombstoned entries; `global ls` reads
  `index.load()` directly (no flag).
- **Lookups skip tombstones**: `by_uuid` / `by_path` ignore removed entries, so a returning folder
  is unregistered and gets a new id; ids are never reused.
- **uuid mismatch is an error**: the folder now holds another project (replaced or re-initialised);
  the entry no longer describes it. The folder itself is re-registered by its own `doctor --fix`.

## Risks
- A temporarily unmounted volume looks like a deleted folder; `--fix` is plan-first and the backup
  makes it reversible by hand.
