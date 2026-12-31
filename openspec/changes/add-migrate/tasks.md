## 1. Base (branch `feat/migrate-base`)
- [x] 1.1 `migration.py`: interface and record; `migrate.py`: runner; the command
- [x] 1.2 `doctor`, `agent start` and registering respect the record; the brief names the handover

## 2. Isolation (branch `feat/migrate-isolation`)
- [x] 2.1 `moves()`, `leave(to)`; `migrate_isolation.py`; `doctor --fix --yes` names the command instead
- [x] 2.2 Root tests and the texts that name the old command

## 3. Tasks (branch `feat/migrate-tasks`)
- [x] 3.1 `Tasks.take`; GitHub: labels, state, priority, comments, dependencies, no duplicates
- [x] 3.2 `migrate_tasks.py`: plan, public repositories, verification, switch
- [x] 3.3 Tests with the fake `gh` and the fake `bd`

## 4. Location (superseded by `add-snapshot-export`, ADR 0031 §5: the command and its code are removed)
- [x] 4.1 Both ends; pack, unpack, verify
- [x] 4.2 Local path; to, from and between other machines (done); a user of its own (open: refused with a message)
- [x] 4.3 Tests with two CL9_HOMEs and a fake `ssh`

## 5. Roll out
- [ ] 5.1 README, skill, release
