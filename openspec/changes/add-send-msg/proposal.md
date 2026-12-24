## Why
The fan-out story (ADR 0005 §5): send every active master agent the same message and collect the
replies, as done by hand for the 2026-12-23 board briefings. cl9 owns the transport, not the
content. Builds on `start` (adapters) and the status hook (master state).

## What Changes
- `cl9 send "<text>" [--force]`: local, changing. Delivers the owner's text unchanged to the
  master session through the screen-manager adapter, followed on the same last line by
  `` (reply with `cl9 msg reply <msg-id>`) ``. Refuses when the master is not running, or when its
  state is `working` or `blocked` unless `--force`. Records `.cl9/msgs/<msg-id>.sent`.
- Message id: `$CL9_MSG_ID` when set, else generated (`<yyyymmdd-hhmm>-<4 hex>`). `broadcast send`
  sets one shared `CL9_MSG_ID` for all targets.
- `cl9 msg reply <id> [-f FILE] [--status done|partial|declined]`: the receiving agent writes
  `.cl9/msgs/<id>.reply.md` (YAML header `project`, `msg`, `date`, `status`; body from FILE or
  stdin). Refuses when there is no `<id>.sent`.
- `cl9 msg ls [--json]` and `cl9 msg show <id> [--json]`: read-only; `show` prints sent / replied /
  missing and the reply. `cl9 broadcast msg show <id>` is the collection across projects.
- Adapters gain `send(m, text)`: tmux `load-buffer` + `paste-buffer -p` + `send-keys Enter` on
  `cl9-<id>`; herdr `hc send cl9-<id> <text>`.
- broadcast: `send` is changing; `msg ls` / `msg show` are read-only; `msg show` and `msg ls`
  support `--json`.

Out of scope: an MCP transport, digests / board decks built on replies, `msg reply` under
broadcast, cleanup of old messages.

## Capabilities
### New Capabilities
- `messages`: send, the msg files and their commands, adapter send, broadcast integration.

### Modified Capabilities
- `broadcast`: read-only / JSON tables learn subcommands (`msg ls`, `msg show`) and `send` gets a
  shared `CL9_MSG_ID`.

## Impact
`screen.py` (send), new `msgs.py`, `cli.py` (`send`, `msg` group), `broadcast.py` (tables,
`CL9_MSG_ID`). e2e: tmux adapter + fake Claude, which already runs `cl9 msg reply <id>` when it
sees the reply line.
