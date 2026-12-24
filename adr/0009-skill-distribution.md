# ADR 0009: The cl9 skill ships with the package

**Date**: 2026-12-24
**Status**: Accepted; built, 2026-12-24

## Context
Agents learn how to work in a cl9 project from the `cl9` skill. It must match the installed cl9.

## Decision
- The skill lives in the package (`src/cl9/skill/SKILL.md`) and is versioned with cl9.
- `cl9 skill install` copies it to `~/.agents/skills/cl9` (`$CL9_SKILL_HOME`) and links it from
  `~/.claude/skills/cl9`. `cl9 skill status` and `doctor` report a missing or outdated copy.
- One global install, no per-project copies.

## Consequences
+ Upgrading cl9 and running `cl9 skill install` keeps agents in step.
- Other harnesses need their own link when we support them.

## Implementation status (2026-12-24)
- **Built:** install, status, doctor check; e2e journey (missing, install, ok, tampered,
  outdated, reinstall, ok) against `CL9_SKILL_HOME` in `tests/e2e/test_skill.py`.
