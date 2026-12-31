# ADR 0031: The node gives the default isolation; projects are snapshotted, exported and imported

**Date**: 2026-12-31
**Status**: Accepted 2026-12-31; built 2026-12-31 (`openspec/changes/archive/2026-12-31-add-snapshot-export`). Not built: `--to` on `snapshot create` and git or GitHub as a store (§3); where §3 and §6 differ on the commands, §6 holds
**Changes**: ADR 0025 (§7: the registry's facts, `retire`, `forget`, only `init` and `import` register), ADR 0021 (the node gives the default isolation), 0027 (§4: a move is an export and an import), 0028 (backup becomes `snapshot`)
**Related**: `docs/principles.md` 1, 4, 7, 10; ADR 0025 (remotes), 0029 (secrets), 0030 (files)

## Context
Projects should be mobile. After a node is gone, its projects are on GitHub, and bringing one to another node means `git clone`, moving the
folder, `cl9 doctor --fix` and `cl9 migrate isolation`, by hand, per project. Its conversation is lost, and so are its secrets.

How agents are isolated (none, nono, a Unix user of their own) is, as a rule, a property of the node: on this laptop everything runs
unsandboxed, on that server every project has a user of its own. Where a project's folder lies follows from it (`/home/cl9-NAME/FOLDER`
under `unix-user`). One user per project is a good match: the account is the agent's identity, its home the project's home, and on Linux it
is the isolation that holds (0021). It assumes full access to the node, which is the case for the nodes we have: pets, kept and administered.

Isolation guards against accidents, not against sabotage (principle 10). Nothing here defends against an agent that wants out.

## Decision

### 1. Node and project
| Layer | Decides | Where |
|---|---|---|
| **Node** | the default isolation, where projects live, the harness's flags, the screen manager | `~/.cl9/node.toml` of the operator |
| **Project** | what it is: name, uuid, type, parts, tasks, storage, harness; an isolation of its own where it needs one | `cl9.toml` (0030) |

The **operator** is the user one logs in as over SSH and that runs cl9 (0021 §5): an admin with sudo, or root. The node's settings are in its
home; nothing in `/etc`, nothing in the projects' homes.
```toml
# ~/.cl9/node.toml
[isolation]
default = "unix-user"          # none | nono | unix-user; without it the node has no opinion
[projects]
root = "~/work"                # optional: where `import` puts projects without a user of their own
[snapshot]
location = "s3:https://ENDPOINT/BUCKET"   # optional: the store of projects that name none; `[snapshot] provider = "none"` opts out
```
Without the file there is no default isolation and no `root`: one laptop needs no file (principle 1). cl9 knows no umbrella folder of
its own; without a `root`, `import` needs `--to DIR`.

### 2. A project may override the default; starting it then asks once
Some projects must not run like the others, such as an admin agent that looks after its node with sudo, or an assistant with more rights than
a sandbox allows. They are ordinary projects otherwise: managed by cl9 and the screen manager, they get tickets and take part.
```toml
[isolation]                    # in cl9.toml; without it, the node's default applies
provider = "none"
```
- **Binary, no ranks**: when the project's isolation differs from the node's default, `cl9 agent start` says so and asks: "penny runs with
  `none`, this node's default is `unix-user`. Start it so?" `--yes` answers for a script.
- **Asked once**: the answer is kept in the project's local state (`.cl9/state.json`) with the isolation it was given for. It is asked again
  only when either side changes.
- A node without a default asks nothing: every project runs as it says.
- An agent cannot start itself, so the question reaches a person or the operator's script.
- A node that cannot provide the isolation refuses (0027).

### 3. Snapshot, export, import
Names as in ZFS: a project is snapshotted while it runs, and exported and imported to leave one node and open on another. There is one
code path; `export` is a snapshot that ends with the project leaving.
```
cl9 snapshot [--to STORE]               # a copy of everything, the project keeps running (replaces `cl9 backup create`)
cl9 snapshot list | restore | check | drop
cl9 export   [--to STORE] [--delete]    # close the agent's sessions, snapshot, leave the index; --delete removes the folder after
cl9 import   STORE/UUID [ssh://NODE] [--to DIR]  # unpack, place by the target node's policy, register; `agent start` resumes the conversation
```
- **They are the operator's commands**, typed outside the project, not by its agent.
- **The store** decides what comes along:

| Store | Carries | |
|---|---|---|
| restic (bucket, local disk) | everything: folder, tickets, secrets, notes, conversation | encrypted (0028's password) |
| git, GitHub | what is committed or can be (0030) | secrets and the conversation stay behind, with a warning saying so |

  git-crypt, where installed, could take secrets into git later; not now.
- **Best effort beyond the folder.** The project's files are guaranteed. What a harness keeps elsewhere, the conversation first of all, is
  taken when its provider can (§4); otherwise the snapshot says it is missing, and the import starts a new conversation.
- **Snapshots while the agent runs** are fine: conversations and tickets change slowly, and beads' export is taken as well (0028). Export
  closes the sessions first, so its state is clean.
- **Import** places the project by the target node's policy: `--to DIR` or `ROOT/NAME`, or a user of its own with its home (0021 §2, 0022; root commands
  shown and asked once). If an index knows the uuid elsewhere as not exported, it refuses (principle 7).
- **An import claims the export**: it removes the `exported` tag from the snapshot before it places or registers the project, so there is
  no second import of one export; importing therefore needs write access to the store.
- **From a plain git clone**: `cl9 import` of a folder registers it in place, as `init` cannot (it refuses a cl9 project).

### 4. The conversation
Claude Code keeps a conversation in `~/.claude/projects/<the folder's path, encoded>/`: `<id>.jsonl`, the folder `<id>/` (subagents, large
tool results) and `memory/`; and checkpoints in `~/.claude/file-history/<id>/`. A snapshot takes them; import puts them under the encoded name
of the new path. Tried on 2026-12-31 (Claude Code 2.1.358): `claude --resume ID` in another folder knew the conversation, also with the old
paths left inside the file.
- The snapshot records the harness's version, and `import` refuses an older one. (A warning by `export` when the installed Claude Code
  is not the latest is not built: nothing cheap says what the latest is.)
- The format is not a documented interface: a test on CI moves a conversation as above, so a change shows.
- Each `Agent` provider (0016) knows its own files; one that cannot carry them says so.

### 5. A move is an export and an import
`cl9 migrate location` (0027 §4) is replaced: export to a store, or to a temporary folder copied to the other node, and import there. The
manual says so. With the conversation along, the handover is optional.

### 7. The registry: facts, and a state read from them
Each machine keeps its own registry (0025); nothing is synchronized. An entry is a project the machine knows of:

| Fact | From |
|---|---|
| **uuid**: the identity. Only `init` makes one; it is never reused. With `cl9.toml` committed, a clone carries it | `init`, `import` |
| **name**: the current one; it may change | `init`, `import`, `refresh` |
| **location**: a path or `ssh://NODE/PATH` | `init`, `import` |
| **the last observation**: found at its location, or not there; with its time | `refresh`, `export` |

The registry also keeps, per node, the fact **retired** with its time: the owner said the node is gone.

**The state is never set; it is read from the facts.** There is no command for it.
- **active**: last found at its location, and its node is not retired.
- **stopped**: last observed as not there (exported, deleted, moved away), or its node is retired.
- **unknown**: its node did not answer the last time; `cl9 list` shows "not reached since T".

| Command | Changes |
|---|---|
| `cl9 init` | a new uuid at this location |
| `cl9 import` | the uuid at its new location: a snapshot, a clone, a folder (§3) |
| `cl9 export` | observes the project as not there |
| `rm -rf` by hand | nothing; the next `refresh` observes it as not there |
| `cl9 registry refresh` | observations only: a path, or a node that answers, is looked at; a node that does not answer changes nothing. It never removes an entry |
| `cl9 registry retire ssh://NODE` | the node is gone. Its projects read as stopped and stay known, to be imported elsewhere. If it answers again, `refresh` shows what is there |
| `cl9 registry forget UUID` | the machine no longer tracks that project. The uuid is not reused |

- **Two active locations for one uuid** is the one error state: `cl9 list` and `doctor` flag it, and cl9 does not resolve it; only the owner
  knows which copy is the project (principle 7).
- **Only `init` and `import` register.** Any other command in a folder that has `cl9.toml` and is not registered says so and names
  `cl9 import .`. A copy in an archive folder is never registered by accident.
- `cl9 list` shows active and unknown entries; `--all` also stopped ones.
- Replaces in ADR 0025: "There is no command to remove an entry" and `global doctor --fix` removing entries whose folder is gone.

### 6. Decided for the spec (2026-12-31)
- **The store** is configured in the project, `[snapshot] location` (was `[backup]`); `--to` overrides it, and `node.toml` may give a default
  for projects that set none.
- **Secrets go into snapshots**, protected by the snapshot's password (ADR 0028 left them out).
- **The snapshot's credentials come from outside** (2026-12-31, replaces the `SNAPSHOT_*` names below as the default): the bucket key
  (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`) and the restic password (`RESTIC_PASSWORD_COMMAND`, `RESTIC_PASSWORD_FILE`, or restic's
  prompt) are read from the caller's environment and passed through to restic. Snapshots are started by the operator, outside any sandbox;
  the agent never holds a key that can delete the bucket or a password that opens it. The single source is the owner's own secret store; a small wrapper
  there sets the variables and runs `cl9 broadcast snapshot create`. The bucket key reaches the whole bucket, so a copy in a project would let
  one misunderstood "clean up the backups" delete every project's snapshots (principle 10).
- **cl9 does not filter the environment**: restic inherits it as it is. A project that snapshots itself (a cron job on a node) holds the three
  as `SNAPSHOT_*` in its own secrets, an explicit grant, supplied like any secret; the rule is never to have both.
- **Commands**: `cl9 snapshot create | list | drop`. `restore` replaces the project in place: unpacked into a sister folder and swapped in,
  the old folder kept beside it under a dated name; refused while the agent runs. Restoring elsewhere is `cl9 import`. There is no
  `snapshot check` and no `snapshot restic`: for those, restic is used directly.
- **Considered and rejected**: a bucket per project, so that each project holds its own key and password: losing the project would lose the
  means to restore it.
- **`.resticignore` is the one list of what is left out** (no `[snapshot] exclude`). Cache folders are each excluded there or kept with a `!`
  line; `doctor --fix` writes the exclude lines, and a snapshot stops on an undecided one unless `--force`.
- **The secret names follow the command**: `BACKUP_RESTIC_PASSWORD`, `BACKUP_AWS_ACCESS_KEY_ID`, `BACKUP_AWS_SECRET_ACCESS_KEY` become
  `SNAPSHOT_…`. cl9 still takes the prefix away and gives the rest to restic. The migration to standard 6 renames the files in `secrets/`;
  no code reads the old names afterwards (principle 11).

## Consequences
+ One way to bring a project anywhere, with its conversation and secrets: the same as a backup, a suspension and a move.
+ A project moves between nodes of different isolation without changing its files.
+ Projects that must run differently are ordinary projects, with one question at their first start.
- `import` with `unix-user` changes the node (users, sudo rules); it assumes full access, and asks.
- The conversation depends on a format of Claude Code's that may change.
- Migrations: `[isolation]` stays only where a project differs from its node; `cl9 backup` becomes `cl9 snapshot`; `migrate location` and its
  move records go.

## Considered and rejected
- **`cl9 clone`**: a clone is a second, independent copy; a project has one instance.
- **Backup and export as two mechanisms**: the same packing twice; they differ only in what happens after it.
- **An operator's agreement against agent-written rights**: guards against sabotage, which is not the aim (principle 10).
- **Ranks of isolation** (stronger needs no yes, weaker does): a rule to learn for no gain; any difference asks once.
- **Settings in `/etc/cl9`**: a second place for one operator.
- **Secrets and conversations in git, encrypted**: one mistake makes them public; later at most, with git-crypt.

- **A state subcommand** (`stop`, `start` of an entry): state would no longer follow what is observed.
- **Event logs or tombstones on the nodes, to replay**: a node that answers shows the truth; one that does not can tell nothing either.
- **Pruning stopped entries after a while**: `forget` is always explicit.
- **Registering on any command in a project's folder**: copies get registered by accident, each with an identity of its own.

## Open
- **Several stores per project**: a local snapshot, one on a file server, one remote. restic keeps one repository per store and copies
  between them (`restic copy`); `[snapshot]` would become a list of stores. Not built; nothing should rule it out.
- **Large data** (an image archive) belongs in a bucket, not in git or every snapshot (ADR 0030 §5).
- What `cl9 list` shows of a node: its default isolation, its exported projects.
- How long snapshots are kept, and who drops old ones. For now none of it: a snapshot is taken by hand (`cl9 snapshot create`),
  old ones are dropped by hand (`cl9 snapshot drop`). No schedule, no retention, no timer in cl9 (owner, 2026-12-31).
