---
type: topic
id: what-is-cl9
title: What cl9 is
updated: '2026-12-24'
sources: [adr/0001-v2-project-standard.md]
tags: [overview]
---
# What cl9 is

A **managed agent environment**: one standard shape for an agent-run project, the way a platform
team ships a managed Postgres. `cl9 init` creates the shape, `cl9 doctor` checks it,
`cl9 doctor --fix --yes` brings a project into it and upgrades it.

The shape: a brief ([[project-shape]]), tasks in beads ([[tasks-beads]]), a [[wiki]] like this
one, a master session, and later `slides/`.

On top sits fleet management: [[federation]] — the index, `broadcast`, `start`, messages.
