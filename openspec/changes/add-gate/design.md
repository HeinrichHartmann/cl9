## Context

ADR 0032. nono 0.83 mediates a command by name and starts it with a minimal environment and a sandbox that holds only what is listed.

## Decisions

- **`cl9-gate` is a thin click group** (`gate.py`) that calls the functions behind `cl9 send`, `msg reply` and `task create`. It has no
  options for `--force`, `--public` or a file to read, which would need the owner or would copy files with the gate's wider reading.
- **The caller** is `CL9_GATE_PROJECT`, a `set_vars` entry of the command sandbox, which nono sets over whatever the agent has. Unset
  (no isolation), it is the project of the working folder.
- **PATH**: nono reserves `PATH` in `set_vars` and passes on the caller's. The profile sets `CL9_GATE_PATH`, and `cl9-gate` takes it as
  its `PATH` before it does anything.
- **The rule is cl9's, not the owner's**: it is added to `.cl9/isolation.agreed.json` only, removed before that is compared with
  `.cl9/nono.json`, and rewritten by `doctor --fix` without a yes.
- **Write access** is the folders of the registered projects and the node's projects root, as they are when the rule is written.
- **Operator's overrides** (`CL9_HOME`, `CL9_TMUX`, `CL9_TMUX_CONF`) present when `doctor` writes the rule are fixed in it; the agent's are not passed.
- **Network and the login keychain** (read) are granted to the gate: tasks at GitHub, Todoist and Linear need them.

## Risks

- The rule goes out of date when a project is registered or a tool moves: `doctor` warns; an agent started before keeps its rule.
- A bug in a gate subcommand writes with access to all projects (accepted, principle 10).
- A reply stays in the replying project (ADR 0005 §5); a sandboxed sender cannot read it there.
