## Why
The reboot story (ADR 0005): `cl9 broadcast start` brings every active project's master session
back into the screen manager, and nothing else. Needs the `[screen]` fields (add-screen-config,
merged) and the status hook (add-status-hook) to know the master session's id.

## What Changes
- `cl9 start`: local, changing. Skips (exit 0, says why) unless the project has label
  `status=active`; does nothing when the master is already running; otherwise starts
  `Manifest.launch_argv(root)` in the screen manager named by `[screen] manager`.
- Screen-manager adapters behind one small interface `running(m) / start(m, root)` (`send`
  comes with the send change):
  - `herdr`: through Herdr's `hc` CLI (`$CL9_HC`, default `hc`): `hc run --bg --no-parent
    --outlive-parent --keep --name cl9-<id> --cwd <root> --label cl9.project=<uuid> -- env
    CL9_MASTER=1 <argv>`; running = `hc ls --json --label cl9.project=<uuid>` non-empty.
  - `tmux`: one session `cl9-<id>` on the server `$CL9_TMUX` (`tmux -L`; default: the user's
    default server): `new-session -d -s cl9-<id> -c <root> -e CL9_MASTER=1 -- <argv>`; running =
    `has-session` succeeds.
  - `none`, missing or unknown manager: `start` fails with "no screen manager configured".
- **Master session id after a fresh start**: `start` deletes `.cl9/sessions/master`, then launches
  with `CL9_MASTER=1`; the status hook, on `SessionStart` with `CL9_MASTER=1`, writes the session
  id to `.cl9/sessions/master` only when that file is missing (children inherit the variable; the
  first session wins). `start` always launches from the manifest (`launch_argv`); `info` prefers the
  pointer; `doctor` warns when it differs from `[master] session` and `doctor --fix` copies it
  into the manifest (and its resume command).
- `start` never answers trust or login prompts; when the master stays at one, `info` shows its
  state from the status file (or none, if hooks are not loaded yet).

Out of scope: Herdr spaces/tabs placement (`hc` has no placement options; `[screen] space` is
kept for later), the editor pane (`editor_argv` is used once placement exists), `cl9 resume`
(owner decision), `send` (next change).

## Capabilities
### New Capabilities
- `start`: the command, the adapter interface, herdr and tmux adapters, master id tracking.

### Modified Capabilities
- `session-status`: hook writes `.cl9/sessions/master` on a master `SessionStart`.
- `global-state`: new overrides `CL9_HC`, `CL9_TMUX`, optional `CL9_TMUX_CONF` (tmux `-f`); the e2e sandbox always sets both
  (private tmux socket; an `hc` stub that fails).

## Impact
New `src/cl9/screen.py` (adapters), `cli.py` (`start`), `hooks/status.sh` (master pointer),
`doctor.py` / `steps.py` (sync), `env.py` (overrides). e2e: tmux adapter on the harness's private
server with the fake Claude.
