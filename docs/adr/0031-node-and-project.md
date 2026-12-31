# ADR 0031: The node decides how projects run; `cl9 clone` puts a project on a node; every node has a steward

**Date**: 2026-12-31
**Status**: Proposed
**Changes**: ADR 0021 (isolation leaves the manifest), 0027 (§3 and §4: the node's policy decides), 0016 (`Isolation` is the node's part)
**Related**: `docs/principles.md` 1, 4, 7, 8, 9; ADR 0018 (scheduled prompts), 0025 (remotes), 0030 (files)

## Context
Projects should be mobile. After a node is gone, its projects are on GitHub, and bringing one to another node means `git clone`, moving the
folder, `cl9 doctor --fix` and `cl9 migrate isolation`, by hand, per project.

The cause is a mix of layers. How an agent is isolated (none, nono, a Unix user of its own) is decided per project, in its manifest, and so
travels with it. But it is a property of the node: on this laptop everything runs unsandboxed, on that server every project has a user of its
own. Where a project's folder lies follows from it (`/home/cl9-NAME/FOLDER` under `unix-user`), so a project cannot say that either.

One user per project is a good match: the account is the agent's identity, its home the project's home, file permissions work without a
daemon, and on Linux it is the isolation that holds (0021). It assumes full access to the node. That is the case for the nodes we have: pets,
kept for a while and administered.

## Decision

### 1. Node and project
| Layer | Decides | Where |
|---|---|---|
| **Node** | the default isolation, exceptions for single projects, where projects live, the harness's flags, the screen manager | `~/.cl9/node.toml` of the operator |
| **Project** | what it is: name, uuid, type, parts, tasks, storage, harness | `cl9.toml` (0030) |

- **The operator** is the user one logs in as over SSH and that runs cl9 (0021 §5): an admin with sudo, or root. The node's settings are in
  its home. There is nothing in `/etc` and nothing in the projects' homes.
- The harness stays with the project: its conversation belongs to it. How it is sandboxed and with which flags is the node's.

### 2. `~/.cl9/node.toml`
```toml
[isolation]
default = "unix-user"          # none | nono | unix-user

[isolation.projects]           # exceptions, by uuid or name; the operator's, never the project's
assistant = "none"             # an assistant with more rights, which must not run in a sandbox
steward   = "none"             # §4

[projects]
root = "~/Projects"            # where projects live without a user of their own
```
- **An exception is the operator's decision**, written on the node. A project cannot give itself more rights: a line in its own files
  would be written by its agent.
- A project may state a **minimum** in its manifest (`[isolation] min = "unix-user"`). A node that cannot meet it refuses the project;
  it is never run with less (0027).
- Without a `node.toml`, the default is `none` and `root` is `~/Projects`: one laptop needs no file (principle 1).

### 3. `cl9 clone`: a project from its repository onto a node
```
cl9 clone git@github.com:me/penny.git                  # this node
cl9 clone git@github.com:me/penny.git ssh://server     # that node, through its own cl9
cl9 clone git@github.com:me/penny.git --to DIR         # this folder, where the node's policy allows a choice
```
The node's policy decides what happens:
- `none`, `nono`: clone into `ROOT/NAME`, register it, `doctor --fix`.
- `unix-user`: make the user and its home (0021 §2, 0022), clone into `/home/cl9-NAME/NAME`, fill the home, register it. The root commands
  are shown and asked for once, as in `cl9 migrate isolation`.

Then `cl9 -p NAME agent start`. The uuid comes from the manifest. If the index of this or another node knows the uuid at another place,
`clone` refuses (principle 7): the project is somewhere already, and moving it is `cl9 migrate location`.

What is not in git does not come along: secrets are given again, tickets in beads come from the repository's export (0030) or from a backup.
Restoring the whole folder from a backup is `cl9 backup restore --from`, which then registers it the same way.

### 4. Every node has a steward
A steward is a cl9 project of type `operations` that administers its node:
- **It is the node's admin agent**: it runs as the operator, without isolation (an exception in `node.toml`), with sudo. It is trusted to keep
  the node working: disks, network, SSH keys, packages, updates, users of projects.
- **Its wiki is the node's knowledge**: how it is set up, what was changed and why, its concepts.
- **Storage is local**: git on the node, no remote; a backup when one is declared.
- **It runs weekly**: an entry in the operator's `cron.toml` (0018) asks it to check that the node is well (disk, memory, updates,
  certificates, backups of its projects) and to report to the owner.
- It is made with the node: `cl9 init --type operations --name steward-NODE` in the operator's home, before any other project.

## Consequences
+ One command to put a project on any node; the user and its home are the node's concern, not the owner's typing.
+ A project moves between nodes with different isolation without changing its files.
+ A trusted assistant and the steward are planned exceptions, not workarounds.
+ Each node has someone who looks after it, and writes down what was done.
- `clone` with `unix-user` changes the node (users, sudo rules); it assumes full access, and asks.
- A migration: `[isolation]` leaves every manifest; what was declared there becomes an exception in the node's file, or the default.
- The steward has root on its node. Its wiki and its reports are the check on it.

## Considered and rejected
- **Isolation in the manifest** (today): the project decides about the node, and a move has to reconcile two policies.
- **Settings in `/etc/cl9`**: a second place for one operator; nothing needs it.
- **`git clone` and `cl9 start` by hand only**: fine with `none`, but with `unix-user` the folder has to be where the user is, which the
  owner then has to know.
- **nono everywhere instead of users**: simpler, but on Linux it cannot close folders inside an open one (0021), and the account as the agent's
  identity is lost.

## Open
- Whether the steward also tends the other projects on its node (`doctor` across all, updates of cl9), or only the node.
- What `cl9 list` shows of a node: its steward, its policy.
