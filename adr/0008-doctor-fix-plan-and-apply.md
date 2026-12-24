# ADR 0008: doctor lists, `--yes` applies; git is the safety net

**Date**: 2026-12-24
**Status**: Accepted; built except the clean-git check, 2026-12-24

## Context
`init` and `doctor --fix` change files in a project. We need a simple, predictable way to do it,
not a transactional engine.

## Decision
- `cl9 doctor` lists findings. `cl9 doctor --fix` lists the repairs it would make (the plan).
  `cl9 doctor --fix --yes` makes them, in order, and stops at the first failure. No rollback, no
  dry-run modes beyond the plan, no partial selection.
- `init` works the same way: shows what it creates, `--dry-run` writes nothing.
- **Git is the safety net.** Before `--yes` changes anything, `doctor` checks that the project's
  git working tree is clean (tracked files committed) and refuses otherwise, so every change can be
  reviewed with `git diff` and undone with git. Projects that are not git repos are refused too.
- The only files cl9 rewrites outside git's reach are its own, gitignored ones under `.cl9/`; the
  manifest is copied to `.cl9/local/backups/` before a rewrite. No other backups.

## Consequences
+ One mental model: look at the list, say yes, check `git diff`.
+ No undo code to maintain.
- A dirty tree blocks `--fix --yes`; commit or stash first (broadcast reports it as that project's
  failure).

## Implementation status (2026-12-24)
- **Built:** plan / `--yes`, `init --dry-run`, stop at first failure.
- **To change:** add the clean-git refusal; reduce backups to the manifest (today every modified
  file is copied to `.cl9/local/backups/<ts>/`).
