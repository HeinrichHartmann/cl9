# ADR 0004: cl9-owned content is versioned and upgraded by migrations

**Date**: 2026-12-24
**Status**: Proposed
**Design**: docs/design.md §9

## Context
The standard will change and we will not get it right first time. Projects must follow those
changes without hand work, but cl9 must not overwrite what projects wrote themselves.

## Decision
- Split everything into **owned by cl9** (manifest format, the cl9 section in AGENTS.md, task
  setup and conventions, wiki layout/schema/headers, hooks, the cl9 skill) and **left to the
  project** (AGENTS.md outside the fence, wiki prose, task text, code, harness settings).
  Tasks and wiki structure are explicitly cl9's.
- Each project records `standard = N` in its manifest. Numbered migrations in the package move
  N-1 → N; `cl9 upgrade` runs the pending ones in order (dry run first, refuses on a dirty tree).
- Mechanical steps are code; steps needing judgment are migration skills that the project's main
  agent carries out, verified by `doctor` before the standard is bumped.
- Migrations touch only owned content.
- Task and wiki data are lossless by contract: setup upgrades keep every issue; a change of task
  technology (e.g. to Linear) migrates everything, with an id map, and aborts if it cannot verify
  completeness.
- The federation contract (discovery, identity, read interfaces, `--json` status) is owned and
  versioned the same way.

## Consequences
+ Upgrades are repeatable, reviewable and safe for project content.
+ The boundary is explicit and can move, via a migration.
- Every change to owned structure needs a migration (and a test).
- Judgment migrations leave projects temporarily between standards.
