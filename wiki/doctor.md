---
type: topic
id: doctor
title: doctor and --fix
updated: '2026-12-26'
sources: [docs/adr/0004-versioned-migrations.md, docs/adr/0008-doctor-fix-plan-and-apply.md, docs/adr/0016-project-and-providers.md]
tags: [commands]
---
# doctor and --fix

- `cl9 doctor` lists what differs from the standard and the manifest (error / warn / info), part by part.
- `cl9 doctor --fix` fixes it at once, stops at the first failure, and prints what is left.
- No clean-tree check: it runs on a dirty tree and outside git. Changes show in `git diff`; only the
  manifest is backed up. `bd init` is skipped, and `doctor` says why, while work is staged or `AGENTS.md`/`.gitignore`
  etc. have changes, since it would commit them.
- `doctor` is the upgrader: it runs on every project, whatever its standard.

See [[project-shape]], [[federation]].
