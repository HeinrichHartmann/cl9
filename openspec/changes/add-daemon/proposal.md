## Why
Prompts should reach agents at set times (morning and shutdown routines), chosen by label. The web UI for all
projects is a permanent process already, but it is started by hand and does not survive a reboot. ADR 0018.

## What Changes
- `cl9 daemon run`: the web UI for all projects plus a scheduler, in one foreground process.
- `cl9 daemon install | uninstall | status`: the same as a launchd agent (macOS).
- `$CL9_HOME/cron.toml`, written by the owner only: entries with `cron`, `to` (label, ids or `all`), `text`.
- `$CL9_HOME/daemon.toml`, written by the owner only: the port and the addresses to listen on; never all of them.
- An audit log of every scheduled prompt, bounded, in the cache folder.
- `cl9 cron list [--json]`: each entry's next time and last result per project.
- The web UI for all projects shows the schedule, read-only.

Out of scope: schedules in projects, starting agents, summaries or notifications to the owner, editing the
schedule by command or UI, authentication (cl9-bhd), comments (ADR 0012), systemd.

## Capabilities
### New Capabilities
- `daemon`: the process, its launchd agent, one per `CL9_HOME`.
- `scheduled-prompts`: the schedule file, when a prompt is due, delivery and its record.

### Modified Capabilities
- `global-state`: the launchd agent's file is the one thing outside `CL9_HOME`; new overrides for tests.
- `ui`: the UI for all projects shows the schedule.
- `messages`: the id of a scheduled prompt.
- `session-status`: an interrupted or failed turn ends as `idle`; compaction changes nothing.

## Impact
New `src/cl9/{sending,schedule,daemon}.py`, `providers/launchd.py`; `cli.py`, `env.py`, `ui/`, the Vue app; new
dependency `cronsim`. `cl9 send` keeps its behaviour, its core moves out of `cli.py`.
