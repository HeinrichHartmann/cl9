## Why
Projects should be mobile and nothing should be lost when a node goes: today a move is `cl9 migrate location` over SSH without the
conversation or the secrets, and a backup leaves the secrets out. The manifest is in `.cl9/`, which git ignores, so a project's declared
target is in no history. Decided in ADR 0030 (files: core, admin, internals) and ADR 0031 (node and project; snapshot, export, import).

## What Changes
- **Standard 6** (one migration): `.cl9/project.toml` moves to `cl9.toml` at the root; `[backup]` becomes `[snapshot]`; the secrets
  `BACKUP_*` become `SNAPSHOT_*`; `tasks.project` and `parent_uuid` move to `.cl9/state.json`.
- **`cl9 snapshot`** replaces `cl9 backup` (create, list, restore, drop): it carries the secrets and the agent's conversation,
  and records the harness's version.
- **`~/.cl9/node.toml`**: the node's default isolation and an optional `root`. A project that differs is asked about once at `agent start`.
- **`cl9 export` and `cl9 import`**: the operator's commands; export closes the agent's sessions, snapshots and leaves the index; import
  places the project by the target node's policy, registers it and resumes its conversation. `import` of a plain clone registers it in place.
- **BREAKING**: `cl9 backup`, `cl9 migrate location` and their move records are removed. A move is export and import.

## Capabilities
### New Capabilities
- `standard-6`: the migration.
- `snapshot`: snapshots of a whole project.
- `export-import`: a project leaves a node and opens on another.
- `node`: the node's settings and the isolation question.
### Modified Capabilities
- `migrate` (still in the change `add-migrate`, which is marked there): `location` is removed.
- `isolation`: the node gives the default.
- `global-doctor`, `project-index`: entries are not removed, only `init` and `import` register.

## Impact
`manifest.py` (path), `migrations/m0006.py`, everything that names `.cl9/project.toml` (16 modules); `backup.py` and `providers/restic.py`
become snapshot; `moving.py`, `tree.py` (packing stays, the move protocol goes); `providers/claude.py` (the conversation's files); `cli.py`;
README, skill, tests.

## Out of scope
git as an export target, git-crypt, the layout `nested` (ADR 0030 §5), committing beads' export, keeping and dropping old snapshots.
