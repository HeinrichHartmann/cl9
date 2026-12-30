# ADR 0028: A project backs itself up with restic; the owner gives it the password

**Date**: 2026-12-30
**Status**: Accepted; not built (#81). Replaces two earlier versions of the same day
**Changes**: ADR 0016 (a new optional part `Backup`)
**Related**: issues #82 (the whole design), #81, #71 (recovery); ADR 0026 (uuid), 0027 (what moves), 0029 (trusted disk, secrets)

## Context
A project's folder can hold data that is in no git remote, often personal. When the project is lost, everything it knew is lost too, first of all the password of its backup. So the password must not come
from the project: **the owner gives it**, and has it already when the project is gone. No key has to be collected, exchanged or found.

## Decision

### 1. Manifest
```toml
[backup]
provider = "restic"                                   # none | restic   (default none)
location = "s3:https://s3.example.com/my-backups"     # full restic URL: scheme, endpoint, bucket (, prefix)
exclude  = ["trash"]                                  # optional, relative to the project's folder
```
What depends on the environment to say where it points (`b2:BUCKET`, a bare bucket name) is refused.

### 2. Three secrets, put in by the owner
| `cl9 secrets set …` | |
|---|---|
| `BACKUP_PASSWORD` | encrypts the backup; from the owner's password manager, one for each project |
| `BACKUP_KEY_ID`, `BACKUP_KEY` | access to the bucket |

- cl9 never makes a password and refuses to back up without one. So there is no backup whose password only the project knows.
- restic gets them as `RESTIC_PASSWORD`, `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`. The names of our own keep them apart from credentials the project uses for its work.
- It needs a provider of secrets: with `[secrets] provider = "none"`, `cl9 doctor` reports an error.

### 3. One repository for each project
- `<location>/<uuid>`: the uuid, not the name, so renaming or moving a project changes nothing.
- **In it**: the project's folder with uncommitted work, its tickets, what the agent noted for itself outside the folder, and the names of the secrets.
- **Not in it**: the secrets themselves (one gets new ones), `exclude`, `.cl9/local`, what can be built again (`node_modules`, `.venv`, `__pycache__`), caches.

### 4. Commands
| Command | Does |
|---|---|
| `cl9 backup create` | back up now. The first run makes the repository, shows the size and asks for a yes |
| `cl9 backup list` | the snapshots: ID, time, size |
| `cl9 backup restore [ID] --to DIR` | unpack the latest, or the one named, into a new or empty folder; never over the project |
| `cl9 backup restore [ID] --from LOCATION/UUID --to DIR` | the same **without the project**, on any machine: asks for the bucket key and the password, and names the secrets to be given again |
| `cl9 backup check` | is the repository intact and readable, with a sample of the data |
| `cl9 backup drop SNAPSHOT-ID` | delete one snapshot, and what only it needed. Shows its time and size and asks for a yes on the terminal; it cannot be undone |
| `cl9 backup restic ARGS…` | restic with location and secrets set: for what cl9 does not wrap, such as `forget --keep-monthly 24 --prune` |

- All work with `-p`, also for a project on another machine.
- `drop` takes one full or unambiguous ID, never "latest" or "all", and says so when it is the last snapshot. Without a terminal it refuses: an agent does not delete backups by the way.
- `restore` beside a living project makes a copy of files. It is not registered: two projects with one uuid would be one too many.
- cl9 deletes nothing by itself and schedules nothing, for now.

### 5. The part `Backup`
`create(paths, exclude)`, `list()`, `restore(id, target)`, `check()`, `drop(id)`. cl9 decides what goes in, the provider how it is stored.

### 6. `cl9 doctor`
It never contacts the bucket; it reports the result of the last run.
- error: a secret is missing; no provider of secrets; `location` not fully qualified.
- warn: no backup yet; the last one failed or is older than 8 days.

## Consequences
+ Little to build: secrets are there already, restic encrypts.
+ A project can open only its own backup, if it has a Unix user and a password of its own.
- **If the password is lost, the backup is lost.** One entry for each project in the password manager; should that become a nuisance, passwords can be derived from one master password later.
- An agent can read its bucket key, and could delete its own backups with it. So the key should reach `<uuid>/` only, and the bucket should keep deleted data for a while. For the same time, `drop` does not free the space.
- Files written during a run may arrive half written, the tickets' database first of all. The test restores a project whose tickets were written meanwhile; if that shows damage, cl9 exports the tickets first.

## Considered and rejected
- **A password made by the project**, encrypted for the owner's public key: needs key pairs, an owner's key on every laptop, and ways to exchange them.
- **The machine backs up all its projects** (Agent Substrate does it that way): a project would no longer be complete by itself, and the machine would hold the passwords of all.
- **duplicity**, which can encrypt for a GPG public key, so that a project can write backups but not read them: needs GPG, builds long chains of increments, and a project could not restore its own files.
- **One repository for all projects**: every password would open every project.
