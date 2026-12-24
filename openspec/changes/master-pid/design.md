## Context
The hook runs as a direct child of Claude, so `$PPID` is Claude (verified on live masters
2026-12-24). Herdr exports `HC_TERMINAL_ID`, tmux `TMUX_PANE`; Claude and its hooks inherit them.

## Decisions
- **Who vs where.** Manifest `[master] session` = who (config, written once). `.cl9/master.pid` =
  where and in what state it runs now (runtime, overwritten freely).
- **Only the master is tracked.** Hook reads the master id by line match on `.cl9/project.toml`
  (POSIX sh). Every event may write, so masters started before the hook appear on their next turn.
- **File format**: `key=value` lines `session`, `pid`, `terminal` (`herdr:<id>`, `tmux:<pane>`, `-`),
  `state`, `since`; temp file + rename.
- **Running** = pid exists and its command name is `claude` (guards pid reuse). No heartbeat.
- **Duplicate.** File names another live `claude` pid: leave it, print a warning on SessionStart
  (stdout goes into the agent's context).
- **Fresh start.** `claude --session-id <uuid>` lets `start` record the id before launch.
- **Send by terminal.** herdr: `hc` send to the terminal id; tmux: `send-keys -t <pane>`. Names and
  labels stay for Herdr display only.

## Risks
- Master outside a screen manager: running, but `send` refuses ("master not in a screen manager").
- opencode has no `--session-id`: a fresh opencode start records nothing; the owner sets the session.
