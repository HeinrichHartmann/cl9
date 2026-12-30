# ADR 0028: The machine backs up its projects, with restic

**Date**: 2026-12-30
**Status**: Proposed; not built (#81). Replaces the first version of the same day, in which each project backed up itself
**Related**: issues #82 (the whole design), #81, #71 (recovery); ADR 0025 (registry), 0027 (the stream of a move), 0029 (trusted disk, secrets)

## Context
A project's folder can hold data that is in no git remote, often personal. **A project cannot be responsible for its own backup**: when it is lost, everything it knew about the backup is lost too, first
of all the password. Getting that password out of every project beforehand needs keys, discovery and trust between machines. It is simpler the other way round: the owner gives it, and so has it.

Agent Substrate, which stores the state of many agents in a bucket, does the same: a supervisor on the machine stores it, and a sandbox never gets near the storage.

## Decision

### 1. Backup is set up for a machine, not in a project
The owner gives a machine three things, once: where to, the access to that place, and the password.

```sh
cl9 backup setup                     # on the machine itself
cl9 backup setup ssh://SERVER        # from the owner's computer
```
- It asks for the location, the bucket key, and the password. It can make a password; then the owner puts it into the password manager and **types it in again**, before anything is stored.
- Location: a fully qualified restic URL, `s3:https://s3.example.com/my-backups`. What depends on the environment to say where it points is refused.
- Kept in `~/.cl9/backup/` of the operator, 0600: one file for each value, as with secrets (ADR 0029). There is no `[backup]` in a project's manifest except `exclude`.
- **One password for each machine.** So a machine that is broken into opens its own backups only.

### 2. One repository for each machine, one snapshot for each project
- `<location>/<machine>`, with the uuid and the name of the project as tags of each snapshot. The uuid stays when a project is renamed or moves; its older snapshots stay with the old machine.
- **The content is the stream of a move** (ADR 0027 §4): the project's folder with uncommitted work, its tickets, what the agent noted for itself. Left out: what can be built again, `exclude`,
  `.cl9/local`, and `secrets/` of the provider `envdir`, of which only the names are kept.
- Each project's stream is made as the user the project runs as, and restic reads it as the operator. So nobody needs new rights, and **a project with a Unix user of its own never sees the password, the
  bucket key or another project's backup**. Projects that run as the operator could read them, as they can read each other's files.
- Tried with restic 0.18: the second run of a stream of 29 MB with a small change sent 0.8 MB; when the command that makes the stream fails, no snapshot is made.

### 3. Commands
| Command | Does |
|---|---|
| `cl9 backup run [PROJECT…]` | backs up all projects of this machine, or those named. One that fails does not stop the others |
| `cl9 backup list [PROJECT]` | the snapshots |
| `cl9 backup check [--read 5%]` | `restic check`, with a sample of the data read back |
| `cl9 backup restore PROJECT [--at ID] --to DIR` | unpacks into DIR, which must be empty or not exist, and names the secrets that have to be given again |
| `cl9 backup restore PROJECT --from LOCATION --to DIR` | the same on any other machine; asks for the bucket key and the password |
| `cl9 backup restic ARGS…` | restic with everything set: for what cl9 does not wrap, such as `forget` |

- **After a machine is lost**: the bucket key and that machine's password bring back all its projects. A new laptop needs nothing else, and nothing changes in a project.
- cl9 never deletes snapshots. A project in migration is left out and named.
- Setting it up is the owner's yes to what is sent; a run does not ask again, so that it can be scheduled later.

### 4. `cl9 doctor`
For the machine, and without contacting the bucket: a warning when no backup is set up, or a project's last one failed or is older than 8 days.

## Consequences
+ Nothing to set up in a project, no key pairs, no dependency but restic on the machine.
- **If the password is lost, the machine's backups are lost.**
- A machine that is broken into could delete its own backups. The bucket should keep deleted data for a while (versioning or object lock), and its key should be limited to `<machine>/`.
- For a single file, restic has to read the project's stream up to that file.

## Considered and rejected
- **Each project backs up itself**, its password encrypted for the project and the owner: needs key pairs, an owner's key on every laptop, and ways to exchange them.
- **A password for each project**: one more to keep for every project, and the machine would hold them all anyway.
- **One password for all machines**: the easiest to keep, but one machine that is broken into opens the backups of all.
- **Encryption by the provider of the bucket or the server**: whoever provides it can read it.
- **A backup of the whole server by its provider**: useful besides, but it restores a machine, not a project.
