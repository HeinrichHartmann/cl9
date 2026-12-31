# ADR 0031: The node decides how projects run, a project may differ; projects are exported and imported

**Date**: 2026-12-31
**Status**: Proposed
**Changes**: ADR 0021 (the node gives the default isolation), 0027 (§4: a move is an export and an import), 0028 (backup and export are two things)
**Related**: `docs/principles.md` 1, 4, 7, 9; ADR 0025 (remotes), 0029 (secrets), 0030 (files)

## Context
Projects should be mobile. After a node is gone, its projects are on GitHub, and bringing one to another node means `git clone`, moving the
folder, `cl9 doctor --fix` and `cl9 migrate isolation`, by hand, per project. Its conversation is lost, and so are its secrets.

The cause is a mix of layers. How agents are isolated (none, nono, a Unix user of their own) is, as a rule, a property of the node: on this
laptop everything runs unsandboxed, on that server every project has a user of its own. Where a project's folder lies follows from it
(`/home/cl9-NAME/FOLDER` under `unix-user`).

One user per project is a good match: the account is the agent's identity, its home the project's home, file permissions work without a
daemon, and on Linux it is the isolation that holds (0021). It assumes full access to the node. That is the case for the nodes we have: pets,
kept for a while and administered.

## Decision

### 1. Node and project
| Layer | Decides | Where |
|---|---|---|
| **Node** | the default isolation, where projects live, the harness's flags, the screen manager | `~/.cl9/node.toml` of the operator |
| **Project** | what it is: name, uuid, type, parts, tasks, storage, harness; an isolation of its own where it needs one (§3) | `cl9.toml` (0030) |

- **The operator** is the user one logs in as over SSH and that runs cl9 (0021 §5): an admin with sudo, or root. The node's settings are in
  its home. There is nothing in `/etc` and nothing in the projects' homes.
- The harness stays with the project: its conversation belongs to it. How it is sandboxed and with which flags is the node's.

### 2. `~/.cl9/node.toml`
```toml
[isolation]
default = "unix-user"          # none | nono | unix-user

[projects]
root = "~/Projects"            # where projects live without a user of their own
```
Without the file, the default is `none` and `root` is `~/Projects`: one laptop needs no file (principle 1).

### 3. A project may choose its own isolation
Some projects must not run like the others. Example: an admin agent for the node, which runs as the operator with sudo to look after disks,
network and SSH keys; or an assistant with more rights than a sandbox allows. They are ordinary cl9 projects otherwise: managed through cl9
and the screen manager, they get tickets and take part in the collaboration.
```toml
[isolation]                    # in the project's cl9.toml; without it, the node's default applies
provider = "none"
```
- **A choice that gives the project more rights than the node's default takes effect only after the operator agreed**, on that node, as
  today's agreement to isolation (0021, `isolation.agreed.json`). The agent can write its own manifest; it cannot give itself rights.
- A choice of less rights than the default (`nono` on a `none` node) needs no agreement.
- A node that cannot provide the chosen isolation refuses the project; it never runs it with less (0027).

### 4. Export and import: a project leaves a node and opens on another
A project has one instance (principle 7). It is not cloned; it is exported and imported, as a pool of disks is (`zpool export`, `zpool import`).
```
cl9 export [--to STORE]            # stop the agent, pack everything, leave the node
cl9 import STORE/UUID [ssh://NODE] # unpack and open it here, or on that node
```
- **Export** stops the agent, waits until nothing writes, and packs the project into an encrypted restic snapshot (0028) in a store: a bucket
  or a local disk. Then the project leaves the index; its folder stays, marked as exported and to where, until the owner removes it.
- **Import** unpacks it on the target, placed by the target node's policy (§2, §3): `ROOT/NAME`, or a user of its own made with its home
  (0021 §2, 0022; the root commands are shown and asked once). Then it registers the project and resumes its conversation. If an index
  knows the uuid at another place as not exported, `import` refuses.
- **Nothing is lost**: the folder with uncommitted work and tickets, the secrets, the agent's notes, and its conversation.
- **A move** (`cl9 migrate location`, 0027 §4) is an export and an import. With the conversation along, the handover becomes optional.

### 5. The conversation comes along
Claude Code keeps a conversation in `~/.claude/projects/<the folder's path, encoded>/`: `<id>.jsonl`, the folder `<id>/` (subagents, large
tool results) and `memory/`; and checkpoints in `~/.claude/file-history/<id>/`. Export packs them; import puts them under the encoded name of
the new path. Tried on 2026-12-31 (Claude Code 2.1.358): `claude --resume ID` in another folder knew the conversation, also with the old paths
left inside the file.
- The format is not a documented interface. A test on CI does exactly this, so a change in it shows.
- Import refuses when the target's Claude Code is older than the one that wrote the conversation.
- Each harness provider (`Agent`, 0016) knows its own files; one that cannot carry its conversation says so, and the import starts a new one.

### 6. Secrets and conversations never go into git
Both are only in encrypted restic snapshots. A private repository is one setting away from a public one, and encrypting files in git is a
can of worms not opened now. So there is no export to git and no import from it.

From git the way is by hand: `git clone`, then `cl9 register` in the folder, which takes up a folder that is a cl9 project already (`cl9 init`
refuses it). The secrets are given again, and the conversation starts new.

### 7. Backup and export are two things
| | Export, import | Backup (0028) |
|---|---|---|
| Meaning | the project leaves the node; one instance | a safety copy; the project keeps running |
| Contains | everything, secrets and the conversation too | the folder and notes; the names of the secrets |
| Afterwards | the project is suspended until it is imported | nothing changes |
| Wants | complete and quick to open | cheap; may be slow, may be on tape |

Both use restic and can share a store.

## Consequences
+ One command to bring a project to any node, with its conversation and secrets; the user and its home are the node's concern.
+ A project moves between nodes of different isolation without changing its files.
+ Projects that must run differently, such as an admin agent, are ordinary projects.
- `import` with `unix-user` changes the node (users, sudo rules); it assumes full access, and asks.
- The conversation depends on a format of Claude Code's that may change.
- A migration: `[isolation]` stays only in projects that differ from their node's default.

## Considered and rejected
- **`cl9 clone`**: a clone is a second, independent copy; a project has one instance.
- **Isolation only in the manifest** (today): every project decides about the node, and a move has to reconcile two policies.
- **Exceptions only in the node's file**: a project that needs to run differently would have to be set up again on every node; the
  operator's agreement gives the same protection.
- **Settings in `/etc/cl9`**: a second place for one operator; nothing needs it.
- **Export to git, secrets and conversation encrypted in it**: one mistake makes them public.
- **nono everywhere instead of users**: simpler, but on Linux it cannot close folders inside an open one (0021), and the account as the agent's
  identity is lost.

## Open
- What `cl9 list` shows of a node: its default isolation, its exported projects.
- Whether `cl9 register` is a command of its own or `init` taking up an existing project.
