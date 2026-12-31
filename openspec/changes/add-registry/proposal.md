**Changed by `add-snapshot-export` (ADR 0031 §7):** entries keep observations and a state read from them, `retire` and `forget` exist, only `init` and
`import` register, and `cl9 migrate location` is gone. Where this change says otherwise, `openspec/specs/registry` holds.

## Why
Projects run on several machines, and cl9 sees one (ADR 0025, #65). Moving a project to another machine (`add-migrate`) needs this first. This is step 1 of ADR 0025.

## What Changes
- The registry (`index.toml`) may hold projects on other machines, by location `ssh://[user@]server[:port]/path`.
- `cl9 registry import LOCATION…`: a project's folder, a pattern, or `ssh://server` for all projects of that machine.
- `cl9 registry list`: what the registry holds, with last seen. `cl9 registry refresh`: go to every project, check it, update last seen.
- `cl9 list` shows them too; `cl9 -p PROJECT CMD` runs a command for one project anywhere; `cl9 --local` is this machine only.
- `cl9 init LOCATION` also on another machine; it makes the folder when only that is missing.
- `cl9 global doctor --fix --yes` also removes entries whose project is gone from its location.

## Capabilities
### New Capabilities
- `registry`: locations, import, and commands for projects on other machines.

## Impact
`location.py`, `index.py` (`[[remote]]`), `providers/ssh.py` (the only place that runs ssh, and cl9 on another machine), cli, lists, projects, global_doctor, env (`CL9_SSH`).

## Out of scope
`broadcast` across machines, `agent attach`, the web UI, a command to remove an entry. Never: synchronizing registries.
