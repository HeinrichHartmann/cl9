# ADR 0018: cl9d serves the web UI and sends scheduled prompts

**Date**: 2026-12-27
**Status**: Accepted; built, 2026-12-27
**Related**: ADR 0005 (index, selectors, messages), 0006 (status hook), 0011 (`cl9 ui`), 0012 (comments), 0016 (providers)

## Context
The owner wants prompts that reach agents at set times: a morning routine, a shutdown routine, for the
projects that carry a certain label. Claude's own loops end with their session, and separate launchd jobs
would not know which projects exist or whether an agent can take a message. The web UI already is a
permanent process for all projects, but it is started by hand and does not survive a reboot.

## Decision

### 1. One daemon, two jobs
- `cl9 daemon run` is one Python process in the foreground: the web UI for all projects (what
  `cl9 global ui` serves) and the scheduler. `cl9 global ui` stays, as the UI alone.
- `cl9 daemon install | uninstall | status` manage it as a launchd agent, which starts it at login and
  again when it ends. It is started through the user's login shell: launchd's own environment does not
  find `hc`, `bd`, `td`. Other systems can run `cl9 daemon run` under their own supervisor.
- Only one scheduler runs per `CL9_HOME`; a second one refuses to start.

### 2. The schedule is the owner's: `~/.cl9/cron.toml`
```toml
[morning]
cron = "30 7 * * mon-fri"    # local time
to = "status=active"         # a label, as `broadcast -l`; or ids "1,4"; or "all"
text = "Morning routine: check open tasks and tell me what needs me."
```
- There is one file at user level and none in the projects. A file in a project could be written by its
  agent, which could then give orders to others. Agents ask the owner for an entry. Today that is an
  agreement; the sandbox will enforce it.
- cl9 only reads the file. The UI shows the schedule but cannot change it: it has no login.
- Labels are the projects' own `[labels]`, so an entry reaches whatever carries the label when it is due.
- An entry that is wrong is reported and does not run; the others do.

### 3. Delivery: once, and only to an agent that can take it
A due prompt goes the way of `cl9 send`, with one message id for all its projects, `<entry>-<UTC time>`, so
`cl9 broadcast msg show <id>` collects the replies.

| The agent | What happens |
|---|---|
| is idle (or started a minute ago) | it is sent |
| is working or blocked | it waits; a newer one of the same entry replaces it |
| does not run | skipped, and reported; cl9d starts no agent |

- After 4 hours a prompt is too late and is dropped, whether the agent was busy or the Mac asleep. Of
  several missed times only the latest counts.
- At most once: cl9d records a prompt before it sends it. If it dies in between, the prompt is reported as
  uncertain and not sent again. A lost reminder is better than an order carried out twice.
- A project gets at most one prompt per round (30 s), so that two entries do not run into each other.

### 4. The library only reads cron expressions
`cronsim` (no dependencies, follows Debian's cron, also when the clocks change) computes the times. A full
scheduler such as APScheduler would bring stores and executors, but not the part that matters here: waiting
for the agent.

## Consequences
+ One process to start and to look after, and it survives a reboot. Comments (ADR 0012) can use the same
  delivery later.
- Each prompt costs tokens and lands in the agent's main conversation: fit for daily routines, not for polling.
- cl9d cannot see a half-typed line in the agent's input. A prompt that arrives then is added to that line.
  `cl9 send` has the same problem.
- cl9d can write to every agent. So it takes prompts from the owner's file only, never over HTTP. Comments from
  the UI (ADR 0012) would change that: whether they need a login is to be decided before they are built.
