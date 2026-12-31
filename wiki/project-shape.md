---
type: topic
id: project-shape
title: The project shape
updated: '2026-12-24'
sources: [docs/adr/0001-v2-project-standard.md, docs/adr/0003-agents-md-cl9-section.md]
tags: [standard]
---
# The project shape

| Path | What | Committed |
|---|---|---|
| `AGENTS.md` (+ `CLAUDE.md` link) | the brief: day one for the master agent | yes |
| `.cl9/project.toml` | manifest: uuid, name, type, labels, master session, screen | no |
| `.cl9/AGENTS.md` | generated cl9 context, pointed to from the brief | no |
| `.beads/` | tasks, see [[tasks-beads]] | yes |
| `wiki/` | knowledge, see [[wiki]] | yes |
| `slides/` | decks worth keeping (planned, ADR 0011) | yes |

Upgrades between standards run as migrations in `doctor --fix` ([[doctor]]).
