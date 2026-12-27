## MODIFIED Requirements

### Requirement: Message ids
The msg id SHALL be `$CL9_MSG_ID` when set, else `<yyyymmdd-hhmm>-<4 hex>` in UTC; a scheduled prompt
has `<entry>-<yyyymmdd-hhmm>` instead (`scheduled-prompts`). Every id (env
or argument) SHALL match `[A-Za-z0-9._-]+` before any file is touched. `cl9 broadcast send` SHALL
make one id, use it for all targets and print it. A guarded refusal is that target's failure; like every changing command it stops the run
unless `--keep-going`.

#### Scenario: Shared id
- **WHEN** `cl9 broadcast --yes --keep-going send "Brief me"` runs over two running projects
- **THEN** both record the same `<id>.sent` and `cl9 broadcast msg show <id>` shows both replies
