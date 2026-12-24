## 1. Hook
- [ ] 1.1 status.sh: master-only; line-match `[master] session`; write `.cl9/master.pid` (session, pid, terminal, state, since); keep a live other pid's file, warn on SessionStart
- [ ] 1.2 Fake Claude: export a terminal id in tests, accept `--session-id`, pass SessionStart stdout

## 2. Commands
- [ ] 2.1 running check `master_pid(root)` (pid alive + command name); unit tests incl. pid reuse
- [ ] 2.2 start: running check; fresh start with `--session-id` and one manifest write; drop CL9_MASTER and pointer
- [ ] 2.3 adapters: `send(terminal, text)` for tmux and herdr; drop `running()` by name
- [ ] 2.4 send/msg guard via running check and `master.pid` terminal
- [ ] 2.5 info (text + json); doctor deletes `.cl9/sessions/`, drops pointer sync

## 3. Tests
- [ ] 3.1 e2e: master started by hand in a private-tmux pane is found by start (no-op) and send (delivers)
- [ ] 3.2 e2e: duplicate instance keeps the first pid; stale file taken over; non-master session writes nothing
- [ ] 3.3 `make test` + `make lint` green

## 4. Review fixes (cl9-98q)
- [ ] 4.1 `started=` in master.pid; running = pid alive + same start time + not `ended`, in Python and the hook; drop the command-name match and `CL9_CLAUDE` from the hook; unreadable start time counts as running
- [ ] 4.2 start restores the manifest when the launch fails
- [ ] 4.3 tmux: `-e HC_TERMINAL_ID=` on new-session; paste buffer named per pane
- [ ] 4.4 hook line match accepts leading whitespace and tabs around `=`
- [ ] 4.5 tests for each new scenario in the specs

## 5. Second review (cl9-97x)
- [ ] 5.1 start deletes a leftover `.cl9/master.pid` just before launching
- [ ] 5.2 hook: `TMUX_PANE` before `HC_TERMINAL_ID`
- [ ] 5.3 when the terminal name is taken (session left with `/clear`, or not yet past its first event), start says so clearly
- [ ] 5.4 paste buffer named after the sending process, not the pane
- [ ] 5.5 hook: `Notification` is `blocked` only for `permission_prompt` and `elicitation_dialog`; other types are ignored
