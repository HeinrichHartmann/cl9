## 1. Adapters
- [ ] 1.1 `env.hc()`, `env.tmux_server()` overrides; `screen.py` with `adapter(m)` → herdr | tmux | none
- [ ] 1.2 herdr: argv for run / ls / send; unit tests on argv and on parsing `hc ls --json`
- [ ] 1.3 tmux: new-session / has-session / send-keys on `-L $CL9_TMUX`; unit tests on argv

## 2. start
- [ ] 2.1 `cl9 start`: active check, running check, launch with `CL9_MASTER=1`, messages; never sends input
- [ ] 2.2 hook: on SessionStart with CL9_MASTER=1 write `.cl9/sessions/master`; `info`/`start` prefer it
- [ ] 2.3 doctor warns on master id mismatch; `--fix` copies it into the manifest

## 3. e2e and docs
- [ ] 3.1 e2e (tmux, private server, fake Claude): reboot restore via `broadcast --yes start`, second run no-op, inactive skipped
- [ ] 3.2 e2e: fresh session id recorded and synced by `doctor --fix --yes`; trust prompt left alone
- [ ] 3.3 ADR 0005/0006 status, README, skill text; `make test`; `openspec validate add-start --strict`
