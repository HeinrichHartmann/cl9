## 1. Index
- [ ] 1.1 `Entry.removed` (load/save round-trip, omitted when empty); `registered()` skips removed unless `include_removed`
- [ ] 1.2 unit tests: round-trip, `next_id` unchanged, removed ignored by selection and parent resolution

## 2. global doctor
- [ ] 2.1 checks (missing folder, missing manifest, uuid mismatch, duplicate names) and exit code
- [ ] 2.2 `--fix` plan / `--yes` apply with index backup under `$CL9_HOME/backups/<ts>/`
- [ ] 2.3 `global ls` marks removed; broadcast fails on an explicitly selected removed id

## 3. e2e and docs
- [ ] 3.1 e2e: delete a portfolio folder → `global doctor` exit 1 → `--fix --yes` → `broadcast info` ignores it, `global ls` shows removed, new init gets a higher id
- [ ] 3.2 README, ADR 0005 status (§7 built), skill text; `make test`; `openspec validate add-global-doctor --strict`
