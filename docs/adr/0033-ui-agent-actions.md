# ADR 0033: The UI stops, starts and restarts agents, behind a PIN

**Date**: 2027-01-01
**Status**: Accepted 2027-01-01
**Changes**: ADR 0011 (the UI was read-only: "nothing here writes"), ADR 0024 (`agent stop`)
**Related**: `docs/principles.md` 10; ADR 0006 (status), issue #215

## Context
Many projects are open at once, and the UI only shows them. The owner wants to stop an agent that is not needed, and start or
restart one, from the phone, without it ever cutting an agent off mid-turn. The UI listens on localhost and the node's tailnet
address, so a write action is reachable from the network.

## Decision
1. **Three actions: stop, start, restart.** Nothing else writes from the UI. Export, suspend, deleting and anything that
   needs supervision stay in the CLI.
2. **Stop waits for the turn.** `cl9 agent stop --wait [SECONDS]` (like `restart --wait`): while the agent is working or
   blocked, wait; then stop it. It closes the agent's session and its Herdr tab, and the Herdr space when that leaves it empty;
   tabs the owner opened there are left alone. The UI's stop is this, run in the daemon in a thread per project, not as a
   subprocess; the row shows "stopping after this turn" with a cancel. Start resumes the recorded conversation; restart is
   `restart --wait`. One code path for CLI and UI.
3. **The states are the ones the status hook already writes** (ADR 0006); none is added or merged: **blocked** (waiting for the
   owner: a permission prompt or a question), **working** (in a turn), **idle** (running, waiting), **stopped** (the project is
   known, no agent runs; also never started). The projects page lists them in that order; the dropdown lists blocked, working
   and idle ones, and a stopped one only while it is the open project (owner, 2027-01-01). "Stopping after this turn" is the label of a pending action, not a state. The UI does
   not say "active": that word is the project's status label and the registry's location state.
4. **A projects page**, reached from the dropdown's first entry: one row per project with its state and always the same three
   buttons, start, stop and restart, in the same place; what does not apply is greyed out (stopped: only start is enabled;
   blocked, working or idle: only stop and restart). The dropdown stays a switcher; nothing is edited in it.
   The order is taken when the page is loaded or refreshed, and rows do not move while it is open: a new state only changes
   the row's label. A pressed button shows a spinner on its row at once and disables all three of the row's buttons until the action is done.
5. **A PIN for the actions.** The daemon takes it as an argument, `cl9 daemon run --pin PIN` or the environment variable
   `CL9D_PIN`; cl9 writes it nowhere. Reading needs none. The first action asks for it on a keypad (as in Penny); a cookie
   derived from the PIN (HMAC) then unlocks actions on that device; another PIN invalidates every cookie. Five wrong tries
   lock it for 30 s. Without a PIN, the UI shows no actions and refuses them.
6. **Against cross-site requests**: an action is a POST that carries a header the page sets and that a foreign site cannot;
   the server also checks `Origin`. The cookie is `SameSite=Strict`.

## Consequences
+ The owner manages running agents from the phone; nobody is cut off mid-turn.
+ One code path: the CLI's `stop --wait` is what the UI runs.
- A PIN is a guard against accidents and a casual visitor on the tailnet, not against someone who can read the operator's
  files (principle 10).
- The daemon now holds work in flight (waiting stops); a daemon restart drops them, and the rows show the agents as they are.
