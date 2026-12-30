## Why
Projects run on several machines, and cl9 sees one (ADR 0025, #65). Moving a project to another machine (`add-migrate`) needs this first. This is step 1 of ADR 0025.

## What Changes
- `cl9 remote add NAME --ssh HOST [--cl9 PATH]`, `remote list`, `remote remove`; kept in `~/.cl9/remotes.toml`.
- `cl9 list` also shows the projects of all remotes, with a column for the machine as soon as there is a remote.
- `cl9 -p PROJECT CMD`: run a command for one project, wherever it is. `cl9 --local CMD`: this machine only.

## Capabilities
### New Capabilities
- `remotes`: other machines, asked over SSH.

## Impact
`remotes.py` (file, cache, which project is meant), `providers/ssh.py` (the only place that runs ssh, and cl9 on another machine), cli, lists, env (`CL9_SSH`).

## Out of scope
`broadcast` across machines, `agent attach`, the web UI, `init` on another machine.
