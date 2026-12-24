# ADR 0004: cl9-owned content is versioned and upgraded by migrations

**Date**: 2026-12-24
**Status**: Accepted; built, 2026-12-24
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
  N-1 → N. **`doctor --fix` runs pending migrations first, then the usual repairs**, as one plan
  with backups, applied with `--yes`. No separate upgrade command.
- **No backward compatibility in the main code path.** Normal commands only understand the
  current standard and refuse older projects ("run `cl9 doctor --fix`"). Migrations are
  self-contained: they work on raw files (TOML as data, file moves), never on cl9's current model
  classes, so they keep working as the model evolves.
- Pre-release (no users besides the owner), format changes may be applied by hand without a
  migration; e.g. `[main]` → `[master]` and the v1 `.cl9/` cleanup on 2026-12-24.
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

## Implementation status (2026-12-24)
- **Built:** `standard = N` in the manifest (now 2); numbered migrations in `src/cl9/migrations/` (m0002: standard 1 → 2, `[main]` → `[master]`, uuid/id, v1 leftovers out of `.cl9/`); `doctor --fix` plans migrations first, applies with `--yes`, backups in `.cl9/local/backups/`; other commands refuse an outdated standard, `doctor` always runs (also under `broadcast`).
- **Not built:** migration skills for steps needing judgment (none needed yet).
