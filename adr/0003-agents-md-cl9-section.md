# ADR 0003: cl9 owns one fenced, versioned section in AGENTS.md

**Date**: 2026-12-24
**Status**: Proposed
**Design**: docs/design.md §5

## Context
An agent starting in a project must know it is a cl9 project, who it reports to, its turf, and
where tasks, wiki and scratch live. The only file every harness reads at start-up is
`AGENTS.md` (Claude Code via `CLAUDE.md` → `AGENTS.md`). Alternatives considered:
- `.claude/rules/cl9.md` (+ `opencode.json` instructions): modular, but per-harness and
  adds harness settings cl9 promised not to own.
- `~/.claude/rules/` global rule: cannot carry per-project facts (name, parent, children).
- `@.cl9/agents.md` import: Claude-only; other harnesses see a bare line.
- Fenced section: proven by beads (`BEGIN … v:1 … hash:… / END`); its failure mode was several
  recipes adding overlapping blocks, which a single owner avoids.

## Decision
cl9 writes exactly one section, `<!-- BEGIN CL9 v:<version> hash:<sha> -->` … `<!-- END CL9 -->`,
generated from `.cl9/project.toml`. `init` adds it, `upgrade` replaces it, `doctor` checks
presence, version, hand edits and staleness. Everything outside the fence belongs to the project
and is never modified by cl9.

## Consequences
+ Works for every harness with no extra settings; versioned and upgradable.
+ Clear ownership inside a shared file.
- The file has two writers; the fence and hash are the contract, so hand edits inside it are lost
  on upgrade (doctor warns first).
