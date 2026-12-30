## Why
The registry names projects on other machines too (ADR 0025), but `cl9 global ui` shows only local ones. The owner wants to see all of them in one place.

## What Changes
- `cl9 global ui` shows every project of the registry: tasks, wiki, slides and the agent's state, live, wherever the project is.
- The selector says the machine, and which projects are not reached.

## Capabilities
### Modified Capabilities
- `ui`: the UI for all projects follows the registry instead of the local index.

## Impact
`ui/live.py`, `ui/__init__.py`, a hidden command `_watch`, `providers/ssh.py` (a command that keeps running), the frontend's selector. Needs `add-registry`.

## Out of scope
cl9d's UI stays local until it has a login (cl9-bhd). Writing anything. `cl9 cron` of other machines.
