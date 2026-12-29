## Why
Projects on a host share a user, so any agent can read the others' files and credentials (#50, ADR 0021).

## What Changes
- `[isolation] provider = "none" | "unix-user"` in the manifest, a new part of the project.
- `cl9 doctor --fix --yes` creates the project's user, moves the project into its home and sets the permissions.
- Everything that runs project code runs as that user.

## Capabilities
### New Capabilities
- `isolation`: what isolation guarantees, how it is set up, who approves
### Modified Capabilities

## Impact
`providers/unix_user.py`, `providers/account.py`, `privileges.py` (new); `process.py`, `doctor.py`, `parts.py`. Default behaviour is unchanged.
