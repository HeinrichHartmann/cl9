---
type: topic
id: federation
title: "Federation: fleet management"
updated: '2026-12-24'
sources: [adr/0005-federation-index-broadcast.md, adr/0006-session-status-hook.md]
tags: [federation]
---
# Federation: fleet management

- **Index** `~/.cl9/index.toml`: uuid, id, path per project. `cl9 global ls`, `cl9 global doctor`.
- **Labels** in the manifest; `status=active` marks projects to restore.
- **broadcast**: `cl9 broadcast [-l k=v] [ids] <cmd>` runs a local command in each project.
- **start**: `cl9 broadcast start` restores every active master session (Herdr or tmux).
- **messages**: `cl9 broadcast send "…"`, agents answer with `cl9 msg reply`, collect with
  `cl9 broadcast --json msg show <id>`.
- **status hook** writes the master session's pid, terminal and state to `.cl9/master.pid` (only the master is tracked).

Built on [[doctor]] and the [[project-shape]].
