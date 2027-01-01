## Context

ADR 0032. nono 0.83 mediates a command by name and starts it with a minimal environment and a sandbox that holds only what is listed.

## Decisions

- **`cl9-gate` is a thin click group** (`gate.py`) that calls the functions behind `cl9 send`, `msg reply` and `task create`. It has no
  options for `--force`, `--public` or a file to read, which would need the owner or would copy files with the gate's wider reading.
- **The caller** is `CL9_GATE_PROJECT`, a `set_vars` entry of the command sandbox, which nono sets over whatever the agent has. Unset
  (no isolation), it is the project of the working folder.
- **Unrestricted**: nono has no such word, so the command sandbox lists `/` (macOS, with `allow_parent_of_protected`, which cl9 adds to
  the agreed copy) or, on Linux, all folders beside those holding nono's state. Network, and on macOS the keychain. Neither the registry
  nor a `PATH` is in the rule: nono passes on the caller's `PATH`, and that is what the gate uses.
- **The rule is cl9's, not the owner's**: it is added to `.cl9/isolation.agreed.json` only, removed before that is compared with
  `.cl9/nono.json`, and rewritten by `doctor --fix` without a yes.
- **Operator's overrides** (`CL9_HOME`, `CL9_TMUX`, `CL9_TMUX_CONF`) that `doctor` runs with, when they differ from the default, are
  fixed in the rule; the agent's are not passed.
- **Replies** go to the sender named by `from-uuid` in the message's header: its `.cl9/msgs/` first, so that a refusal leaves nothing
  behind; then the note, through the code of `send`.

## Risks

- Not run against a real nono yet: whether a command sandbox takes `/` (`make e2e-nono`, and once on a Linux node).
- On Linux, a file or folder that appears beside nono's state (in `/`, the home, `~/.local`) is covered after `doctor --fix`.
- A bug in a gate subcommand runs unrestricted (accepted, principle 10).
