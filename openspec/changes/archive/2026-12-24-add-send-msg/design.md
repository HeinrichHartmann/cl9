## Decisions
- **Text unchanged, one appended clause** on the last line, so a harness that submits per line
  still sees the instruction with the text (the fake reads lines).
- **tmux send via paste buffer**: `load-buffer -b cl9-<project id> -`, `paste-buffer -b … -p -d -t
  =cl9-<project id>:`, `send-keys -t … Enter`, all on `-L $CL9_TMUX`. Bracketed-paste markers appear
  only when the app requests them (real Claude does; the fake's `read` sees plain lines, one turn
  per line — expected).
- **Guard on working/blocked**: interrupting a working agent or typing into a permission prompt is
  the harm ADR 0005 names; idle, started or unknown states send.
- **Files, not a store** (ADR 0005 §5): `.cl9/msgs/` is gitignored with the rest of `.cl9/`.
- **Subcommand-aware tables**: the read-only / JSON tables key on `"msg ls"`, `"msg show"`
  (first two words) in addition to single commands.

## Risks
- Herdr `hc send` semantics for multi-line text are Herdr's; cl9 passes the text as one argument.
