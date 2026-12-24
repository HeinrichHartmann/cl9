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
- Before applying, the git tree must be clean (tracked files, `.cl9/` and nested repos excluded):
  git is the safety net. Only the manifest is backed up.
- `doctor` is the upgrader: it runs on every project, whatever its standard.

See [[project-shape]], [[federation]].
