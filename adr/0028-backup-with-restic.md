# ADR 0028: Backups with restic, one repository per project in a shared bucket

**Date**: 2026-12-30
**Status**: Proposed
**Changes**: ADR 0023 (the secrets provider gets `generate` and `get`), 0016 (a new optional part `Backup`)
**Related**: issue #74 (`cl9 secret init` instead of creating the store on `unlock`)

## Context
A project's folder can hold data that is in no git remote: records and exports that are gitignored on purpose, often personal. Today each project backs
itself up in its own way, or not at all. The owner keeps one bucket for all of cl9 and gives out no bucket per project. Every project's data must be
unreadable to every other project and to whoever holds the bucket's key.

restic encrypts on the client, with one master key per **repository**. A repository can have several **keys** (passwords), and every key opens all of it.
A **snapshot** is one run over some paths, marked with tags, host and paths. Snapshots in one repository share its encryption, so separate keys
mean separate repositories. Borg and Kopia work the same way.

## Decision

### 1. Manifest
```toml
[backup]
provider = "restic"                 # none | restic   (default none)
location = "s3:https://s3.us-west-002.backblazeb2.com/cl9-store"   # full restic repository URL: scheme, endpoint, bucket (, prefix)
exclude  = [".direnv", "trash"]     # optional, relative to the project folder; `.cl9/local` is always left out
```
- `location` is a **fully qualified** restic repository URL: backend scheme, endpoint host and bucket, optionally a prefix. Shorthands that
  depend on the environment to say where they point (`b2:BUCKET`, a bare bucket name, a default region) are rejected by the manifest check. One
  reads the manifest and knows exactly where the data goes. Backblaze is reached through its S3 API (`s3:https://…`), so the same form works
  for any S3-compatible store.
- The repository is `<location>/backup/<uuid>`, where `uuid` is the project's id from ADR 0026, not its name. A rename doesn't move the repository,
  and the bucket listing shows no project names.
- `[backup]` needs a secrets provider: `cl9 doctor` reports an **error** when `provider = "restic"` and `[secrets] provider = "none"`.
- What is backed up: the whole project folder, minus `exclude`, `.cl9/local` and caches (`--exclude-caches`). `.cl9/gopass` is included, since it is
  encrypted already.

### 2. Secrets provider: `generate` and `get`
Two methods are added to `Secrets` (ADR 0023):

| Method | Does | Locked store |
|---|---|---|
| `generate(name, length=40)` | makes a random value, stores it as `name`, and returns nothing; fails if `name` exists | works when the provider can add while locked (gopass can) |
| `get(name) -> str` | returns the value, for cl9's own use in a child process's environment | `PartError("locked: cl9 secret unlock")` |

- cl9 still never prints a secret or puts one on a command line or in a file. `get` exists only to fill the environment of a process cl9 starts.
  For restic, cl9 uses `RESTIC_PASSWORD_COMMAND` through the provider's `argv`, so the master password does not even pass through cl9's memory.
- `none` raises `PartError` for both.

### 3. Entries
| Entry | What | Made by |
|---|---|---|
| `backup/restic-password` | the repository's working key | `generate`, on the first `cl9 backup` |
| `backup/s3-key-id`, `backup/s3-key` | access to the S3 bucket (for Backblaze: an application key, which works on its S3-compatible API), handed over as `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` | the owner: `cl9 run -- gopass insert -f …`; `cl9 doctor` names a missing one |

The bucket key is transport only: holding it gives encrypted bytes. A key limited to the prefix `backup/<uuid>/` is recommended but not required.

### 4. Commands: `cl9 backup`
`backup` is used for both the section and the command, as `[secrets]` goes with `cl9 secret`. *Snapshot* is the name of one run and is used
inside the command (`snapshots`). It is not the name of the feature: `snapshot` would also read as a git or filesystem snapshot.

| Command | Does |
|---|---|
| `cl9 backup` | one run. **The first time**: `generate("backup/restic-password")`, `restic init`, then the run |
| `cl9 backup snapshots` | lists the snapshots |
| `cl9 backup check [--read 5%]` | `restic check`, with a sample of the data read back |
| `cl9 backup restore [ID] --target DIR` | restores into `DIR`, which must be empty or not exist; never into the project folder |
| `cl9 backup restic ARGS…` | runs `restic ARGS…` against the project's repository, with its secrets in the environment: everything cl9 does not wrap |
| `cl9 backup key add` | adds a second, **recovery** key (asked for on the tty, e.g. kept in a password manager), so the backup opens without `.cl9/gopass` |

- **Confirmation before upload.** A run that would send more than `confirm_above` (default 100 MB; first runs always) prints the size, the
  repository and the host's network if it is known, then waits for `yes` on the tty. There is no flag that skips it.
- **Retention is not cl9's.** cl9 never forgets or prunes, and has no retention setting. The owner uses restic directly:
  `cl9 backup restic forget --keep-monthly 24 --prune`. This keeps cl9 thin: one wrapper instead of every restic option.
- **No scheduled backups.** A run is started by hand. Scheduling (`cl9 cron`, ADR 0024, together with a way to confirm without a tty) is left for a
  later ADR.

### 5. `cl9 doctor`
- error: `[backup]` without a secrets provider; no bucket-key entries; `location` is not fully qualified.
- warn: secrets locked; no snapshot yet; the newest snapshot is older than 8 days; no recovery key (`restic key list` shows only one).
- info: the time and size of the last snapshot.

## Consequences
- One bucket for all projects; each project's data opens only with its own key.
- No deduplication across projects. Projects rarely share files, so this costs little.
- **The recovery key is the single point of failure.** The working key lives in `.cl9/gopass`, on the machine and inside the backup it opens.
  Without a recovery key held elsewhere, losing the machine means losing the backup. Doctor warns until one is added.
- A whole-bucket key can delete other projects' snapshots, though not read them. Prefix-limited keys or B2 object lock would close that. Both are
  left for later.

## Alternatives considered
- **One repository, snapshots tagged per project.** This rules out separate keys: every key would read every project.
- **A bucket per project** (as cloud-admin does for web projects). It works, but the owner does not want to give out buckets.
- **`[snapshot]` / `cl9 snapshot`.** Rejected because the name is the unit of one run, not the feature (see §4).
- **The store passphrase as the repository key.** One secret fewer, but the two cannot be rotated apart. Section 4's `key add` gives the same
  recovery with separate keys.
