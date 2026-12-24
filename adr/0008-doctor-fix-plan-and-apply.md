# ADR 0008: doctor lists, `--yes` applies; git is the safety net

**Date**: 2026-12-24
**Status**: Accepted; built, 2026-12-24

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
  reviewed with `git diff` and undone with git. Projects that are not git repos are refused too. Nested git repos inside the project tree (untracked folders with their own `.git`) are not dirt: cl9 only cares about the root repo. (A nested repo inside an otherwise untracked parent shows as the parent directory and does count as dirt.)
- The only files cl9 rewrites outside git's reach are its own, gitignored ones under `.cl9/`; the
  manifest is copied to `.cl9/local/backups/` before a rewrite. The one other exception is the index: `cl9 global doctor --fix --yes` copies it to
  `$CL9_HOME/backups/<ts>/index.toml` before tombstoning (it lives outside any git repo). No other backups.

## Consequences
+ One mental model: look at the list, say yes, check `git diff`.
+ No undo code to maintain.
- A dirty tree blocks `--fix --yes`; commit or stash first (broadcast reports it as that project's
  failure).

## Implementation status (2026-12-24)
- **Built:** plan / `--yes`, `init --dry-run`, stop at first failure.
- **Built:** `doctor --fix --yes` refuses (before any change, migrations included) when the git tree has
  uncommitted changes or untracked non-ignored files (`.cl9/` is excluded: it is never committed), or when the folder is not a git repo; the check runs only right before applying, and only when there are actions ("nothing to fix" on a dirty tree succeeds); plan-only
  `--fix` still prints the plan; under `broadcast` it is that project's failure. `init` is not subject to
  the check (it runs on fresh folders). Backups are reduced to the manifest, copied to
  `.cl9/local/backups/<ts>/` before a rewrite; no other file backups, no saved git-config values (the plan
  note shows the old value).
