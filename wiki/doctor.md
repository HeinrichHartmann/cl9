---
type: topic
id: doctor
title: doctor and --fix
updated: '2026-12-24'
sources: [adr/0004-versioned-migrations.md, adr/0008-doctor-fix-plan-and-apply.md]
tags: [commands]
---
# doctor and --fix

- `cl9 doctor` lists findings (error / warn / info).
- `cl9 doctor --fix` prints the repair plan; `--yes` applies it, stopping at the first failure.
- No clean-tree check: it runs on a dirty tree and outside git. Changes show in `git diff`; only the
  manifest is backed up. `bd init` is skipped, with a note, while work is staged or `AGENTS.md`/`.gitignore`
  etc. have changes, since it would commit them.
- `doctor` is the upgrader: it runs on every project, whatever its standard.

See [[project-shape]], [[federation]].
