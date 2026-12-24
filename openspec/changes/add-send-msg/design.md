## Decisions
- **Text unchanged, one appended clause** on the last line, so a harness that submits per line
  still sees the instruction with the text (the fake reads lines).
- **tmux send via paste buffer** (`load-buffer -` + `paste-buffer -p -d`, bracketed paste) then
  `send-keys Enter`, so multi-line text arrives as one prompt; buffer named `cl9-<id>`.
- **Guard on working/blocked**: interrupting a working agent or typing into a permission prompt is
  the harm ADR 0005 names; idle, started or unknown states send.
- **Files, not a store** (ADR 0005 §5): `.cl9/msgs/` is gitignored with the rest of `.cl9/`.
- **Subcommand-aware tables**: the read-only / JSON tables key on `"msg ls"`, `"msg show"`
  (first two words) in addition to single commands.

## Risks
- Real Claude may queue text while busy; the guard plus `--force` keeps that explicit.
- Herdr `hc send` semantics for multi-line text are Herdr's; cl9 passes the text as one argument.
