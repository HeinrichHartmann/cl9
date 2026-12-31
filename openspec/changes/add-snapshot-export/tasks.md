Each step: a Sonnet subagent in a worktree of its own, on main, `make test` before the push; then an Opus review; findings decided now or later.

## 1. Standard 6 (cl9-aw7)
- [ ] 1.1 `m0006`: `.cl9/project.toml` -> `cl9.toml`; `[backup]` -> `[snapshot]`; `secrets/BACKUP_*` -> `SNAPSHOT_*`; `tasks.project`, `parent_uuid` -> `state.json`
- [ ] 1.2 Every reader and writer of the manifest uses `cl9.toml`; a project is found by `cl9.toml`; nothing reads the old path except `m0006`
- [ ] 1.3 `doctor` names `cl9.toml` when it is not committed (cl9 does not commit for the agent)
- [ ] 1.4 Tests: the migration on a standard-5 project (with and without backup, secrets, Todoist id); all fixtures on standard 6

## 2. Snapshot
- [ ] 2.1 `cl9 snapshot create|list|restore|check|drop|restic` replaces `cl9 backup`; `[snapshot]`; secrets `SNAPSHOT_*`
- [ ] 2.2 Secrets are in the snapshot; the conversation's files and the harness's version too
- [ ] 2.3 Tests with the fake and the real restic

## 3. Node
- [ ] 3.1 `~/.cl9/node.toml`: `[isolation] default`, `[projects] root`; without the file no default, no root
- [ ] 3.2 `agent start` asks once when the project's isolation differs from the node's default; `--yes`; kept in `state.json`

## 4. Export and import
- [ ] 4.1 `cl9 export [--to STORE] [--delete]`: close the sessions, snapshot, leave the index, mark the folder
- [ ] 4.2 `cl9 import STORE/UUID [ssh://NODE] [--to DIR]`: unpack, place (`none`/`nono`: `--to` or `ROOT/NAME`; `unix-user`: the user and its home), register, resume
- [ ] 4.3 `cl9 import DIR`: a plain clone registered in place
- [ ] 4.4 A CI test moves a Claude conversation to another folder and resumes it (fake claude), and the import refuses an older harness

## 5. Remove the move
- [ ] 5.1 `cl9 migrate location`, `moving.py`'s protocol and its records go; README says how to move: export, copy, import

## 6. Roll out
- [ ] 6.1 README, skill, principles and ADR status (0030, 0031 Accepted; 0027 §4 and 0028 superseded in part)
