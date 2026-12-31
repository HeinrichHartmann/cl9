# ADR 0008: doctor lists, `--yes` applies

**Date**: 2026-12-24
**Status**: Accepted; built, 2026-12-24. **Superseded in part by 0016**: there is no plan and no `--yes`. `cl9 doctor` prints what
differs, `cl9 doctor --fix` fixes it at once, stops at the first failure and prints what is left; `init --dry-run` prints the
differences. Still valid: no clean-tree check, the guard before `bd init`, and the backups. `cl9 global doctor` still has `--yes`.

## Context
`init` and `doctor --fix` change files in a project. We need a simple, predictable way to do it,
not a transactional engine.

## Decision
- `cl9 doctor` lists findings. `cl9 doctor --fix` lists the repairs it would make (the plan).
  `cl9 doctor --fix --yes` makes them, in order, and stops at the first failure. No rollback, no
  dry-run modes beyond the plan, no partial selection.
- `init` works the same way: shows what it creates, `--dry-run` writes nothing.
- **No clean-tree check.** `--fix --yes` runs on a dirty working tree and outside git. (Changed
  2026-12-24, owner: it first refused unless the tree was clean. Most of what it writes is gitignored
  `.cl9/`, which never shows in `git diff`; agents' trees are often dirty; so the check mostly blocked the
  one command that has to work everywhere.) Changes to tracked files are small and show in `git diff`
  next to the project's own edits.
- `bd init` commits staged work and changes in its own integration files (`.gitignore`, `AGENTS.md`,
  `CLAUDE.md`, `.claude/`, `.codex/`, `.cursor/`, `.agents/`), so that repair is skipped, with a note, while
  any of those is present. Outside a git repo `bd init` creates one; the plan says so.
- The manifest is copied to `.cl9/local/backups/` before a rewrite. The one other exception is the index: `cl9 global doctor --fix --yes` copies it to
  `$CL9_HOME/backups/<ts>/index.toml` before tombstoning (it lives outside any git repo). No other backups.

## Consequences
+ One mental model: look at the list, say yes, check `git diff`.
+ No undo code to maintain.
- cl9's edits can land in the same diff as an agent's unfinished work.

## Implementation status (2026-12-24)
- **Built:** plan / `--yes`, `init --dry-run`, stop at first failure; no clean-tree or not-a-git-repo
  refusal in `doctor --fix --yes`.
- **Built:** Backups are reduced to the manifest, copied to
  `.cl9/local/backups/<ts>/` before a rewrite; no other file backups, no saved git-config values (the plan
  note shows the old value).
