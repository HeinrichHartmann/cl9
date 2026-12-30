# ADR 0028: Backups with restic, one repository per project in a shared bucket

**Date**: 2026-12-30
**Status**: Accepted; not built (#81)
**Changes**: ADR 0016 (a new optional part `Backup`)
**Related**: issues #81, #74 (the key pairs, ADR 0023 §2: needed first), #71 (recovery)

## Context
A project's folder can hold data that is in no git remote: records and exports that are gitignored on purpose, often personal. Today each project backs
itself up in its own way, or not at all. The owner keeps one bucket for all of cl9 and gives out no bucket per project. Every project's data must be
unreadable to every other project and to whoever holds the bucket's key.

restic encrypts on the client, with one master key per **repository**. A repository can have several **keys** (passwords), and every key opens all of it.
A **snapshot** is one run over some paths, marked with tags, host and paths. Snapshots in one repository share its encryption, so separate keys
mean separate repositories. Borg and Kopia work the same way.

**A backup has to open without the machine it was made on.** Its password must not be only on that machine and inside the backup.

## Decision

### 1. Manifest
```toml
[backup]
provider = "restic"                                   # none | restic   (default none)
location = "s3:https://s3.example.com/my-backups"     # full restic URL: scheme, endpoint, bucket (, prefix)
exclude  = ["trash"]                                  # optional, relative to the project's folder
```
- `location` is **fully qualified**: scheme, endpoint and bucket, optionally a prefix. What depends on the environment to say where it points (`b2:BUCKET`, a bare bucket name) is
  refused. Backblaze is reached through its S3 API, so one form works for every S3 store.
- It needs a secrets provider: with `[secrets] provider = "none"`, `cl9 doctor` reports an error.
- **What is backed up**: the project's folder, and what the agent noted for itself about the project, which lies outside. Left out: `exclude`, `.cl9/local`, what can be built again
  (`node_modules`, `.venv`, `__pycache__`), and caches.

### 2. The data, and next to it the password for its readers
| Repository | Holds | Opens with |
|---|---|---|
| `<location>/<uuid>/data` | the project | a random password, made on the first backup |
| `<location>/<uuid>/keys` | `backup.age`: that password, encrypted for the project **and** for the owner; also `.cl9/gopass`, `unlock.age`, the public keys and the manifest | no password of its own (`--insecure-no-password`): the secrets in it are encrypted already |

- **Two ways in** (ADR 0023 §2): the project with its own key, while its store is unlocked; the owner with the owner's key, always, also when nothing is left but the bucket.
- `keys` is written before `data`, every time, so no data is stored whose password is not there.
- Another project as a reader (`cl9 trust`, ADR 0023 §2) means one more public key in `backup.age`; `data` does not change. It can then read all snapshots, older ones too. Taking a reader
  away needs a new password for `data`.
- Whoever can read the bucket sees uuids, the manifest and the names of secrets, but no secret and nothing of the project's data.
- The uuid, not the name, is in the path (ADR 0026): renaming or moving the project changes nothing.

### 3. Secrets
- The password is only in `.cl9/backup.age`, never in the clear on disk. restic gets it through `RESTIC_PASSWORD_COMMAND`, which decrypts that file with the project's or the owner's key.
- `backup/s3-key-id` and `backup/s3-key`, the access to the bucket, are entries the owner makes: `cl9 run -- gopass insert -f …`. They reach restic as `AWS_ACCESS_KEY_ID` and
  `AWS_SECRET_ACCESS_KEY` through the `argv` there is already. cl9 first checks that they are there, since `argv` leaves out what is missing.
- **The bucket key should be limited to the prefix `<uuid>/`**, one for each project. An agent can read its project's secrets, and with a key for the whole bucket it could delete the backups
  of all projects.

### 4. Commands
| Command | Does |
|---|---|
| `cl9 backup` | one run: `keys`, then `data`. The first time it makes the password and both repositories. Needs `.cl9/owner.pub` |
| `cl9 backup snapshots` | lists the snapshots |
| `cl9 backup check [--read 5%]` | `restic check`, with a sample of the data read back |
| `cl9 backup restore [ID] --target DIR` | the project's own way: restores into DIR, which must be empty or not exist; never into the project's folder |
| `cl9 backup restore --from LOCATION/UUID --target DIR` | the owner's way, **without the project**: on a machine of the owner's, or with the recovery code. Asks for the bucket key |
| `cl9 backup restic ARGS…` | restic against `data`, with the secrets set: for everything cl9 does not wrap |

- **After a machine is lost**: `restore --from` on a machine of the owner's, then `cl9 doctor --fix` in DIR, and `cl9 migrate location` to wherever it shall live. The uuid is in the registry of
  every machine that knew the project.
- **Confirmation before upload.** The first run, and every run that would send more than 100 MB, prints size and destination and waits for a yes on the terminal. No option skips it.
- **Retention is not cl9's.** It never forgets or prunes: `cl9 backup restic forget --keep-monthly 24 --prune`.
- **No scheduled backups** for now: that needs an answer to the confirmation first.
- While a project is in migration (ADR 0027), no backup is made.

### 5. `cl9 doctor`
It never contacts the bucket: it reports the result of the last run, which is kept in `.cl9/local/`.
- error: no secrets provider; entries missing; `location` not fully qualified.
- warn: no backup yet; the last one failed or is older than 8 days.
- info: time and size of the last one.

## Consequences
+ One bucket for all projects, and no password to invent or keep: the owner's key opens every backup.
+ A project can read its own backup only.
- **If all the owner's machines and the recovery code are lost, all backups are lost** (ADR 0023 §2).
- After the owner's key was replaced, the next run brings the new `backup.age` and `unlock.age` into `keys`. If the old key was stolen, `data` needs a new password too.
- No deduplication across projects. They rarely share files.
- Files that are being written during a run, such as the tickets' database, may arrive half written. The test restores a project whose tickets were written meanwhile; if that shows damage,
  cl9 exports the tickets first.

## Considered and rejected
- **The password only in the project's store** (the first version of this ADR): after the machine is lost, the only copy is inside the backup it opens. A recovery key for each project
  would solve it, but there would be one more to keep for each project.
- **restic with public keys directly**: restic knows passwords only.
- **One repository, snapshots tagged for each project**: every key would read every project.
- **A bucket for each project**: the owner does not want to give out buckets.
- **`[snapshot]` / `cl9 snapshot`**: that is the name of one run, not of the feature.
