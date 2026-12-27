## Decisions
- **Modules.** `schedule.py` computes, from entries, state and a given `now`, what is due, waiting and too late.
  Apart from reading and writing its two files it does no I/O, starts no thread and never asks the clock itself,
  so every rule is testable with a fixed time. `sending.py` is the core of `cl9 send` without click.
  `daemon.py` has the loop, the lock and the server.
- **`sending.send(project, text, msg_id, force)`** raises typed errors: not running, no terminal, busy (with the
  state), already sent, not reached, uncertain. `cl9 send` turns them into its present messages, word for word.
- **Selection** reuses `broadcast.select`. Parsing of `to` lives next to it: `key=value`, `1,4`, `all`.
- **A round, every 30 s:** read the schedule; find due entries; expand `to` into (entry, project) and store them
  as waiting; then for each project try its oldest waiting prompt only. Time is the wall clock, so waking from
  sleep needs no special case. The latest time not after `now` comes from `CronSim(..., reverse=True)`, whose
  start is exclusive: ask from one second after `now`'s second.
- **State** in `$CL9_HOME/state/cron.json`, written atomically by the daemon only: per entry its expression and
  the last time handled, the waiting prompts, and the last result per project. An entry that is new or whose
  expression changed starts at `now`, so adding one never fires for the past.
- **Order when sending:** the result `sending` is stored, then the prompt is sent, then the outcome is stored.
  `sending` found at start becomes `uncertain`. The `.sent` file with the same id is a second guard.
- **Waiting prompts use the entry as it is now**: a changed text is sent as changed, a removed entry's prompts
  are dropped.
- **Lock:** `fcntl.flock` on `$CL9_HOME/state/daemon.lock` for the life of the process; it also tells `status` and
  `cron list` whether a daemon runs. No pid file.
- **Threads:** one per HTTP server, one for the scheduler; the main thread waits and tries missing addresses again. An exception in a round is
  logged and the next round runs; it must not end the UI, nor stop the scheduler silently.
- **launchd:** `providers/launchd.py` is the only code that knows `launchctl`, and starts it through
  `providers/process.py`. Label `cl9d`, `RunAtLoad`, `KeepAlive`, output to `daemon.log` in the cache folder, program
  `$SHELL -lc 'exec cl9 daemon run …'` with the absolute path of `cl9`, and `CL9_HOME` when set. The
  architecture test names it as an exception for `cli.py`; ADR 0016 gets one line on it.
- **Overrides for tests:** `CL9_LAUNCHCTL` (executable) and `CL9_LAUNCH_AGENTS` (folder). The e2e sandbox always
  sets both; no test reaches the real launchd.

- **Local time** is the system's IANA zone, read anew each round, never the fixed offset of `datetime.now().astimezone()`:
  with that, a daily 2:30 entry fires twice when the clocks go back (tried). `cronsim` also takes six fields; check for five.
- **Look first, then record:** whether the agent is ready is checked before `sending` is stored.
- **Ready** is `agent.status()` as it is: hook record, session, live pid, start time. No new state, no heartbeat timer.
  `cl9 send` still refuses a working agent without `--force`; for cl9d only `blocked` holds a prompt up.
- **Not ready, no terminal, blocked, refused by the screen manager:** nothing was sent, so the prompt goes (back) to waiting.
- **Audit log:** `audit.py`, append and prune; pruning rewrites the file atomically.
- **`daemon.log`:** the login shell opens it for appending (launchd would not start the job without the folder); the daemon copies it to `daemon.log.1` and truncates it in place, and only when its
  output is that file. Writing to the log never raises.
- **Timeouts** of 10 s when sending and in `started_of`, not when an agent is launched: `cl9 start` would forget one that comes
  up late; `TimeoutExpired` is no `OSError`. In `send` it means uncertain.
- **Addresses:** one HTTP server and thread per address, all with one hub. Connect before binding: with address reuse, an address
  can be bound while another server has the port on `0.0.0.0`.
- **Last round:** its time is in the state file, for `cron list` and `status`. `ThrottleInterval` 60 in the launchd agent.

## Risks
- A prompt pasted into a half-typed line: accepted (ADR 0018).
- After a granted permission the hook says `blocked` until the turn ends, so a prompt may wait longer than needed: accepted.
