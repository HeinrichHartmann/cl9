## 1. Hook
- [ ] 1.1 status.sh: terminal field; read `[master] session` by line match; write/take over `master.lock`; duplicate `dup` + SessionStart stdout line; remove lock on own SessionEnd
- [ ] 1.2 Fake Claude: export a terminal id in tests, accept `--session-id`, `SessionStart` stdout passthrough

## 2. Resolver and commands
- [ ] 2.1 `master_lock(root)` resolver (pid alive + command name); unit tests incl. pid reuse
- [ ] 2.2 start: resolver for running; fresh start with `--session-id` and one manifest write; drop CL9_MASTER and pointer
- [ ] 2.3 adapters: `send(terminal, text)` for tmux and herdr; drop `running()` by name
- [ ] 2.4 send/msg guard via resolver and lock terminal
- [ ] 2.5 info (text + json) and doctor: master state, duplicate warning, delete leftover `.cl9/sessions/master`, drop pointer sync
- [ ] 2.6 ui: master state from the resolver

## 3. Tests
- [ ] 3.1 e2e: master started by hand in a private-tmux pane is found by start (no-op) and send (delivers)
- [ ] 3.2 e2e: duplicate instance warned; stale lock taken over
- [ ] 3.3 `make test` + `make lint` green
