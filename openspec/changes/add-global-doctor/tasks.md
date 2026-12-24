## 1. Index
- [x] 1.1 `Entry.removed` (load/save round-trip, omitted when empty); `registered()`, `by_uuid`, `by_path` skip removed
- [x] 1.2 unit tests: round-trip, `next_id` unchanged, removed ignored by selection, parent resolution and identity (returning folder gets a new id)

## 2. global doctor
- [x] 2.1 checks (missing folder, missing manifest, uuid mismatch, duplicate names) and exit code
- [x] 2.2 `--fix` plan / `--yes` apply with index backup under `$CL9_HOME/backups/<ts>/` (same ts format; nothing written or backed up when the plan is empty; exit 0 after fixing)
- [x] 2.3 `global ls` marks removed; broadcast fails on an explicitly selected removed id

## 3. e2e and docs
- [x] 3.1 e2e: delete a portfolio folder → `global doctor` exit 1 → `--fix --yes` → `broadcast info` ignores it, `global ls` shows removed, new init gets a higher id; uuid mismatch case; second `--fix --yes` is a no-op
- [x] 3.2 README, ADR 0005 status (§7 built), ADR 0008 (index backup is the second exception), skill text; `make test`; `openspec validate add-global-doctor --strict`
