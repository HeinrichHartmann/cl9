## Context
ADR 0033 decides; this notes how it is built.

## Decisions
- **One code path**: `cl9/actions.py` holds start, stop and restart; the CLI commands and the UI call it. A wait can be called off from
  another thread until the agent is being ended.
- **Only cl9d has actions**: `ui/control.py` is given to the server by the daemon. Without it there is no `do_POST`, so the other servers
  refuse every writing method as before.
- **One pending action per project**, in a thread of its own, kept in memory: `action` and `error` are columns of `/api/projects`. Every open
  event stream gets an `agent` event when one begins or ends; the projects page also asks every 3 s, as states change through the hook.
- **Cross-site**: header `X-CL9-Action`, `Origin` equal to `Host`, cookie `SameSite=Strict; HttpOnly`.
- **The PIN** is in the daemon's memory. `run` takes `CL9D_PIN` out of its environment so that agents it starts do not inherit it. For
  launchd, `install` writes it into the agent's file, mode 600, its one stored place.
- **Herdr**: `hc kill` then `hc rm`. Herdr closes the pane of an ended terminal, the tab with its last pane and the space with its last tab,
  so panes and tabs the owner opened stay. tmux does the same with `kill-pane`.

## Non-Goals
Actions on projects of other machines; export, suspend, deactivate or `--force` from the UI.

## Risks
- Plain HTTP: the PIN and cookie cross the private network unencrypted by cl9.
- A daemon restart drops waiting stops; the rows then show the agents as they are.
- An agent of OpenCode reports no state, so it shows as stopped.
