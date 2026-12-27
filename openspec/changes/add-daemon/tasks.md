## 1. Sending
- [ ] 1.1 `sending.py`: the core of `cl9 send` with typed errors; `cl9 send` keeps its messages, its tests stay unchanged
- [ ] 1.2 timeouts for the screen managers' commands and for `started_of`
- [ ] 1.3 status hook: `StopFailure`, `Interrupt`, `SessionStart` with source `compact`; the fake Claude can send them; line in ADR 0006

## 2. Schedule
- [ ] 2.1 dependency `cronsim`; `schedule.py`: parse and check entries; `to` next to `broadcast.select`
- [ ] 2.2 due, waiting, missed and state as functions of a given `now`; a unit test for each scenario in `scheduled-prompts`, with fixed times and time zone, including both clock changes
- [ ] 2.3 `cl9 cron list [--json]`

## 3. Daemon
- [ ] 3.1 `daemon.py`: lock, rounds, UI and scheduler in one process, SIGTERM; `cl9 daemon run`
- [ ] 3.2 `providers/launchd.py`; `cl9 daemon install | uninstall | status`; overrides `CL9_LAUNCHCTL` and `CL9_LAUNCH_AGENTS`; architecture test and the line in ADR 0016

## 4. UI
- [ ] 4.1 `/api/cron` and a read-only view in the UI for all projects; `make ui-check`

## 5. e2e (tmux on the private server, fake Claude, fake launchctl)
- [ ] 5.1 a due prompt reaches the labelled projects only, and `broadcast msg show` collects the replies
- [ ] 5.2 busy, then idle: sent once; not running: skipped; restart: not sent again
- [ ] 5.3 second daemon refuses; install twice, port taken and freed again, hanging screen manager, uninstall; SIGTERM
- [ ] 5.4 `cron list` and `daemon status` change nothing (`test_mutations.py`)

## 6. Docs
- [ ] 6.1 README, skill (agents never edit `cron.toml`, they ask the owner), `docs/design.md`; `openspec validate add-daemon --strict`
