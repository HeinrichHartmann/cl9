# ADR 0002: Tasks are beads, set up without its agent integration

**Date**: 2026-12-24
**Status**: Accepted; built, 2026-12-24
**Design**: docs/design.md §4

## Context
Projects need one durable task tracker agents can use. beads (`bd`) is already in use in
several projects and works well for agents. But `bd init` also installs git hooks and
per-harness agent integration: in Signals-2027 a single `bd init` touched ~20 files across
`.claude/`, `.codex/`, `.cursor/`, `.agents/skills/` and `.beads/hooks/`, and wrote three
overlapping beads sections into `AGENTS.md` (unfenced starter text plus two fenced recipe blocks).

## Decision
- beads is the only task provider for now (`tasks.provider = "beads"`).
- `cl9 init` creates the tracker only: `bd init --skip-agents --skip-hooks --non-interactive`.
- Agent guidance about tasks comes from the cl9 section in `AGENTS.md` (ADR 0003) and the
  beads skill installed globally; cl9 installs no per-harness beads settings.
- No git hooks. cl9 does not hook into git; agents read history instead. `init` passes
  `--skip-hooks`; `doctor --fix` uninstalls beads hooks and restores a hijacked
  `core.hooksPath` (their only uses, JSONL export/import and commit trailers, do not apply
  with a Dolt remote).
- `doctor` checks the tracker and flags beads integration debris, suggesting
  `bd setup <recipe> --remove`; it never removes it itself.

## Consequences
+ One tracker, one place agents learn about it, clean repos.
- Lose beads' automatic `bd prime` session hooks and commit trailers; agents run `bd prime`
  when told to.
- Projects already initialised need a one-off cleanup, proposed by `doctor`.

## Implementation status (2026-12-24)
- **Built:** `init` runs `bd init --skip-agents --skip-hooks --non-interactive --quiet` (`$CL9_BD`, default `bd`); `--tasks-provider beads|none`; `doctor` checks `.beads/`, `bd` available, no beads git hooks / `core.hooksPath`, no beads blocks in `AGENTS.md`; `doctor --fix` undoes the `core.hooksPath` take-over.
- **Not built:** a second tasks provider (the interface is the `[tasks] provider` key only).
