# ADR 0003: cl9 context lives in `.cl9/AGENTS.md`; the brief gets one pointer line

**Date**: 2026-12-24 (revised the same day)
**Status**: Accepted; built, 2026-12-24
**Design**: docs/design.md §5

## Context
An agent starting in a project must know it is a cl9 project, who it reports to, its turf, and
where tasks, wiki and scratch live. The only file every harness reads at start-up is the brief,
`AGENTS.md` (Claude Code via `CLAUDE.md` -> `AGENTS.md`), and it is committed. Many project repos
are public (copytype), so portfolio facts (parent, children, clients, session ids) must not be
committed.

Rejected:
- A fenced, versioned cl9 section inside `AGENTS.md` (first version of this ADR, piloted on
  Math/copytype/Signals-2027): leaks portfolio facts into committed, sometimes public, files.
- `.claude/rules/cl9.md` or `opencode.json` instructions: per-harness settings cl9 does not own.
- `~/.claude/rules/` global rule: cannot carry per-project facts.
- `CLAUDE.local.md`: Claude-only and a second brief file next to the project's.

## Decision
- All cl9 state lives in `.cl9/`, gitignored as a whole: manifest, generated `.cl9/AGENTS.md`, scratch.
- The committed brief carries exactly one line, written by cl9:
  `This project is managed via cl9 (agentic workflow federation); for details see @.cl9/AGENTS.md`
  (an `@` import for Claude Code, a pointer for other harnesses).
- `doctor --fix` regenerates `.cl9/AGENTS.md`, adds the pointer, removes the legacy fenced section;
  `doctor` errors when `.cl9/` is not ignored or is tracked.

## Consequences
+ Nothing private is committed; the brief stays owned by the project apart from one line.
+ Works for every harness; `.cl9/AGENTS.md` can be regenerated at will (no hand-edit detection needed).
- A clone has no cl9 state; the federation exists on the owner's machine only.

## Implementation status (2026-12-24)
- **Built:** generated, gitignored `.cl9/AGENTS.md`; the one pointer line `@.cl9/AGENTS.md` in the committed brief; `.gitignore` gets `.cl9/`; `doctor` checks both, `doctor --fix` regenerates and adds the pointer.
