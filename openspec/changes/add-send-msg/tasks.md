## 1. Transport
- [x] 1.1 adapter `send`: tmux (paste buffer + Enter on `-L $CL9_TMUX`), herdr (`hc send cl9-<id>`); unit tests on argv
- [x] 1.2 `cl9 send [--force]`: running + state guard, msg id, append reply clause, write `.sent`, print id

## 2. Files and commands
- [x] 2.1 `msgs.py`: id validation, paths, `---` header read/write (no YAML dep), atomic writes
- [x] 2.2 `cl9 msg reply` (FILE or stdin, `--status`, refuses unknown id)
- [x] 2.3 `cl9 msg ls` / `cl9 msg show` with `--json`

## 3. broadcast
- [x] 3.1 subcommand-aware read-only / JSON tables; `send` gets a shared `CL9_MSG_ID`; click-tree test updated

## 4. e2e and docs
- [x] 4.1 e2e (tmux private server, fake Claude): start, send, fake replies, `msg show` replied; guard on `working` with and without `--force`
- [x] 4.2 e2e: `broadcast --yes send` over two projects, shared id, `broadcast --json msg show <id>` collects both
- [x] 4.3 ADR 0005 §5 text (clause appended to the last line) and status (§5 built), README, skill text (how an agent replies); `make test`; `openspec validate add-send-msg --strict`
