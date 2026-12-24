## Context
The hook runs as a direct child of Claude, so `$PPID` is Claude (verified on live masters
2026-12-24). Herdr exports `HC_TERMINAL_ID`, tmux `TMUX_PANE`; Claude and its hooks inherit them.

## Decisions
- **Who vs where.** Manifest `[master] session` = who (config, written once). `.cl9/master.pid` =
  where and in what state it runs now (runtime, overwritten freely).
- **Only the master is tracked.** Hook reads the master id by line match on `.cl9/project.toml`
  (POSIX sh). Every event may write, so masters started before the hook appear on their next turn.
- **File format**: `key=value` lines `session`, `pid`, `started`, `terminal` (`herdr:<id>`, `tmux:<pane>`, `-`),
  `state`, `since`; temp file + rename.
- **Running** = pid alive, same start time as recorded (`LC_ALL=C TZ=UTC ps -o lstart= -p <pid>`),
  state not `ended`. Pid + start time identifies a process; a command name does not: after a reboot
  the pid may be another project's Claude. `ps` printing nothing for a live pid (macOS sandbox)
  counts as running: never start or lock in a duplicate on missing evidence. No heartbeat.
- **Duplicate.** File names another process that is still the running master: leave it, print a warning on SessionStart
  (stdout goes into the agent's context).
- **Fresh start.** `claude --session-id <uuid>` lets `start` record the id before launch.
- **Send by terminal.** herdr: `hc` send to the terminal id; tmux: `send-keys -t <pane>`. Names and
  labels stay for Herdr display only.

## Risks
- Master outside a screen manager: running, but `send` refuses ("master not in a screen manager").
- opencode has no `--session-id`: a fresh opencode start records nothing; the owner sets the session.
- opencode has no hook, so cl9 never sees its master running and a second `start` fails on tmux. No
  project uses opencode today; tracked as its own bead.
- A launch that succeeds but dies before the first prompt leaves a recorded session that cannot be
  resumed; tracked as its own bead.
- Terminal order: tmux before Herdr, since a tmux started inside a Herdr terminal is the inner one.
- Known limits, tracked as beads: masters in a sandbox that hides process start times or blocks signals;
  masters on a tmux server other than cl9's.
