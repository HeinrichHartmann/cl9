## Context
ADR 0006 status hook already writes `.cl9/sessions/<sid>.status` with Claude's pid (`$PPID`;
verified on live masters 2026-12-24). Herdr exports `HC_TERMINAL_ID` to every process in a
terminal, tmux exports `TMUX_PANE`; Claude and its hooks inherit them.

## Decisions
- **Who vs where.** Manifest `[master] session` = who (config). `master.lock` = where it runs now
  (runtime, overwritten freely). The manifest is never written on a normal run.
- **Hook writes the lock.** It is the only code running inside the session. It reads the master id
  with a line match on `.cl9/project.toml` (`session = "<id>"` in `[master]`; POSIX sh, no parser).
  Every event (not just SessionStart) may take the lock, so sessions started before the hook take it
  on their next turn.
- **Lock format** (one key per line, sh-friendly): `session=<sid>`, `pid=<pid>`,
  `terminal=herdr:<id>|tmux:<pane>|`, `since=<iso>`. Written via temp file + rename.
- **Liveness** = pid exists and its command name is `claude` (the harness binary; `CL9_CLAUDE`'s
  basename in tests). Guards pid reuse. No heartbeat.
- **Duplicates.** Lock held by another live `claude` pid → hook does not touch the lock, writes
  `dup` as a fifth field in its status line, and on SessionStart prints a one-line warning to stdout
  (Claude adds SessionStart stdout to the agent's context). `doctor` and `info` warn.
- **Fresh start.** `claude --session-id <uuid>` lets cl9 choose the id up front, so the one-time
  manifest write happens in `start`, before launch, and the hook finds a matching master at once.
- **Send by terminal.** herdr: `hc` send to the terminal id; tmux: `send-keys -t <pane>`. Labels
  and `cl9-<id>` names stay for display only.

## Risks
- A master in a terminal without a screen manager has an empty terminal: running, but `send`
  refuses ("master not in a screen manager").
- opencode harness: no `--session-id`; fresh start for opencode keeps today's behaviour minus the
  pointer (record nothing; owner sets the session). Noted, not solved here.
