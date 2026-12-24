# cl9 v2: project standard

`cl9` scaffolds and lints projects so a federation of agent-run workspaces looks and
works the same way. It does **not** start, configure or track agent sessions; harnesses
(Claude Code, OpenCode) run stock, inside a screen manager (Herdr) and optionally a
sandbox (nono). Design: [`adr/0001-v2-project-standard.md`](adr/0001-v2-project-standard.md).
v1 (the session manager) lives on the `v1` branch.

## The standard

| Part | Where |
|---|---|
| Manifest: name, type, advisory parent, master session, screen manager, tools, tasks | `.cl9/project.toml` (local state in `.cl9/local/`, gitignored) |
| Day-one brief for the master agent | `AGENTS.md`, with `CLAUDE.md` → `AGENTS.md` |
| Tasks | beads (`.beads/`, `bd` on PATH) |
| Knowledge | `wiki/index.md`, `wiki/schemas/page.schema.json`, markdown pages with front matter |
| Git | observed: upstream sync, uncommitted changes, wiki committed |

## Commands

```bash
cl9 init [PATH] -t <type> [--parent P] [--dry-run] [--force]   # scaffold; never overwrites without --force
cl9 doctor [PATH] [-v] [--strict]                              # compliance check (alias: cl9 lint)
cl9 ls [ROOT] [--all] [--check]                                # list projects under ~/Projects
```

Types: development, project, domain, operations, research, publishing.

## Development

```bash
make test    # pytest
make lint    # ruff
make install # uv tool install
```
