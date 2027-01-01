## Why
The web UI only shows the agents. The owner wants to stop, start and restart them from the phone without ever cutting one off
mid-turn (ADR 0033, issue #215).

## What Changes
- `cl9 agent stop --wait [SECONDS]`, sharing the wait with `restart --wait`; a stopped agent's Herdr terminal is also removed.
- The daemon's UI gets stop, start and restart, behind a PIN given to the daemon, and a projects page grouped by state.
- `cl9 daemon run --pin PIN` (or `CL9D_PIN`) and `cl9 daemon install --pin PIN`.
- `cl9 ui` and `cl9 global ui` stay read-only.

## Capabilities
### Modified Capabilities
- `ui`: actions behind a PIN, projects page, what the selector lists.
- `agent`: `stop --wait`; stop takes the terminal away.
- `daemon`: the PIN, and the actions it runs.
