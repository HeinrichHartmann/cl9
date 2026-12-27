## Context
ADR 0020 has the decisions. A profile is data; the harness is a provider.

## Decisions
- `profiles.of(spec)` is the only place that resolves a name: shipped, then project, then host. Shipped names come first,
  so a redefinition has no effect; it is reported as well.
- A broken host file does not stop projects that use shipped or own profiles. `cl9 global doctor` reports it.
- A manifest without `profile` uses `harness` as the name, and a `resume` line in it is used as it is.
- `exec sh "<script>"` instead of walking up the process tree: Claude runs hooks through a shell, and dash (Debian,
  Ubuntu) keeps that shell as the parent where bash and macOS replace it.

## Risks
- Sessions that run while `doctor --fix` changes the hook entries: both forms write the same record on macOS.
