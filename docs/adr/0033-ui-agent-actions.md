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
3. **Three states**, from the status the hook writes: **working** (in a turn, or blocked on a question), **idle** (running,
   waiting), **stopped** (the project is known, no agent runs). The projects page lists them in that order; the project
   dropdown shows working and idle first and stopped ones below.
4. **A projects page**, reached from the dropdown's last entry: one row per project with its state and the buttons that
   apply (stopped: start; idle or working: stop, restart). The dropdown stays a switcher; nothing is edited in it.
5. **A PIN for the actions.** The daemon takes a PIN from its configuration (`~/.cl9/daemon.toml`, the operator's file; never
   committed, never in the repository). Reading needs none. The first action asks for it on a keypad (as in Penny); a cookie
   derived from the PIN (HMAC) then unlocks actions on that device; changing the PIN invalidates every cookie. Five wrong tries
   lock it for 30 s. Without a PIN configured, the UI shows no actions.
6. **Against cross-site requests**: an action is a POST that carries a header the page sets and that a foreign site cannot;
   the server also checks `Origin`. The cookie is `SameSite=Strict`.

## Consequences
+ The owner manages running agents from the phone; nobody is cut off mid-turn.
+ One code path: the CLI's `stop --wait` is what the UI runs.
- A PIN is a guard against accidents and a casual visitor on the tailnet, not against someone who can read the operator's
  files (principle 10).
- The daemon now holds work in flight (waiting stops); a daemon restart drops them, and the rows show the agents as they are.
