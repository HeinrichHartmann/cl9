Each step: a Sonnet subagent in a worktree of its own, on main, `make test` before the push; then an Opus review; findings decided now or later.

## 1. Standard 6 (cl9-aw7)
- [x] 1.1 `m0006`: `.cl9/project.toml` -> `cl9.toml`; `[backup]` -> `[snapshot]`; `secrets/BACKUP_*` -> `SNAPSHOT_*`; `tasks.project`, `parent_uuid` -> `state.json`
- [x] 1.2 Every reader and writer of the manifest uses `cl9.toml`; a project is found by `cl9.toml`; nothing reads the old path except `m0006`
- [x] 1.3 `doctor` names `cl9.toml` when it is not committed (cl9 does not commit for the agent)
- [x] 1.4 Tests: the migration on a standard-5 project (with and without backup, secrets, Todoist id); all fixtures on standard 6

## 2. Snapshot
- [x] 2.1 `cl9 snapshot create|list|restore|drop` replaces `cl9 backup` (`restore` in place, ADR 0031 §6); `[snapshot]`; secrets `SNAPSHOT_*`
- [x] 2.2 Secrets are in the snapshot; the conversation's files and the harness's version too
- [x] 2.3 Tests with the fake and the real restic

## 3. Node
- [x] 3.1 `~/.cl9/node.toml`: `[isolation] default`, `[projects] root`; without the file no default, no root
- [x] 3.2 `agent start` asks once when the project's isolation differs from the node's default; `--yes`; kept in `state.json`

## 4. Export and import
- [x] 4.1 `cl9 export [--to STORE] [--delete]`: close the sessions, snapshot, record the observation "not there" in the registry (the entry stays, ADR 0031 §7), mark the folder; with `--delete` remove it after the snapshot was checked; it refuses on undecided cache folders unless `--force` (reuses `snapshot.undecided_caches`)
- [x] 4.2 `cl9 import STORE/UUID [ssh://NODE] [--to DIR]`: unpack, place (`none`/`nono`: `--to` or `ROOT/NAME`; `unix-user`: the user and its home), register, put the conversation in place (no start)
- [x] 4.3 `cl9 import DIR`: a plain clone registered in place
- [x] 4.4 A CI test moves a Claude conversation to another folder and resumes it (fake claude), and the import refuses an older harness
- [x] 4.5 Review fixes: `export` tags its snapshot `exported`; `import` refuses an untagged newest one, and `import DIR` an exported folder that is behind (`--force`); `--delete` says what is lost; real restic tests for the unreadable file and the round trip

## 4b. Registry (ADR 0031 §7)
- [x] 4b.1 Entries keep facts: uuid, name, location, last observation (found / not there, time); nodes keep `retired` with its time; state is derived (active, stopped, unknown), never set
- [x] 4b.2 `refresh` observes only and never removes; `export` observes "not there"; `cl9 registry retire ssh://NODE`; `cl9 registry forget UUID`
- [x] 4b.3 Two active locations for one uuid: flagged by `cl9 list` and `doctor`; `list` hides stopped entries, `--all` shows them
- [x] 4b.4 Only `init` and `import` register; other commands in an unregistered folder with `cl9.toml` say `cl9 import .`; `global doctor --fix` no longer removes entries
- [x] 4b.5 Tests: a folder removed by hand, a node that does not answer, a retired node, forget, two active locations, an archive copy not registered

## 5. Remove the move
- [x] 5.1 `cl9 migrate location`, `moving.py`'s protocol and its records go; README says how to move: export, import (nothing is copied by hand)

## 6. Roll out
- [x] 6.1 README, skill, principles and ADR status (0030, 0031 Accepted; 0027 §4 and 0028 superseded in part)
