## Why

An agent inside nono may write only its own project, so `cl9 send` and `cl9 task create --to`, which write into another project,
fail there. ADR 0032 decides the way out.

## What Changes

- A second entry point `cl9-gate` with `send PROJECT TEXT`, `reply ID`, `task PROJECT TITLE`, `list`, calling the same functions as `cl9`.
- The profile cl9 writes mediates `cl9-gate` under a command sandbox of its own; `doctor --fix` keeps the rule current.
- `CL9_SANDBOX=nono` for an agent started in nono, and a hint on permission errors.
- A message sent through the gate names the sending project.

## Capabilities

### Modified Capabilities

- `isolation`: the gate, its rule in the profile, the hint.
- `messages`: sending and replying through the gate.
- `tasks`: leaving a task through the gate.

## Impact

`pyproject.toml`, `gate.py`, `providers/nono_gate.py`, `providers/nono.py`, `sending.py`, `cli.py`, README, skill.
Out of scope: Unix users, other machines, agent mail (ADR 0032, open).
