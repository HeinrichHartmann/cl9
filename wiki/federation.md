---
type: topic
id: federation
title: "Federation: fleet management"
updated: '2026-12-30'
sources: [docs/adr/0005-federation-index-broadcast.md, docs/adr/0006-session-status-hook.md, docs/adr/0026-uuids-and-names.md]
tags: [federation]
---
# Federation: fleet management

- **Index** `~/.cl9/index.toml`: the set of projects, uuid and path each. `cl9 list`, `cl9 global doctor`.
- **Which project**: its name or the beginning of its uuid; it must fit exactly one. There are no numbers. Terminals are
  `name-uuid4`, e.g. `math-b0a1`.
- **Labels** in the manifest; `status=active` marks projects to restore.
- **broadcast**: `cl9 broadcast [-p a,b] [-l k=v] <cmd>` runs a local command in each project.
- **start**: `cl9 broadcast start` restores every active master session (Herdr or tmux).
- **messages**: `cl9 broadcast send "…"`, agents answer with `cl9 msg reply`, collect with
  `cl9 broadcast --json msg show <id>`.
- **status hook** writes the master session's pid, terminal and state to `.cl9/master.pid` (only the master is tracked).

Built on [[doctor]] and the [[project-shape]].
