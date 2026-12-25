---
type: topic
id: tasks-beads
title: Tasks are beads
updated: '2026-12-24'
sources: [adr/0002-tasks-beads-only.md]
tags: [standard, tasks]
---
# Tasks are beads

Every project tracks work in [beads](https://github.com/gastownhall/beads): `bd ready`,
`bd create`, `bd close`. cl9 runs `bd init --skip-agents --skip-hooks`, installs no git hooks and
undoes beads' `core.hooksPath` take-over. No TODO files.

Labels drive the cl9 work loop: `agent:sonnet`, `agent:opus-review`, `agent:master`, `owner`.
