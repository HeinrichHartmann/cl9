# ADR 0013: Storage is a declared part of a project; GitHub is managed through `gh`

**Date**: 2026-12-25
**Status**: Accepted; built 2026-12-25
**Related**: ADR 0001 (standard), 0004 (migrations), 0008 (`doctor --fix`)

## Decision
- The manifest says where a project is stored: `[storage] provider = "github" | "git" | "none"`,
  chosen with `cl9 init --storage`. The default is `git`: nothing leaves the machine unasked.
- `github` is `git` with an `origin` on GitHub. cl9 creates the repository (private) and sets
  visibility and Pages as declared; everything else (issues, pull requests) agents do with `gh`.
- `doctor --fix` applies only what the manifest declares. Undeclared visibility or Pages are left as
  they are, so adopting existing projects cannot publish, hide or upload anything.
- cl9 never pushes to a repository that has content; pushing work stays with the agents.
- Pages use GitHub Actions as their source, because projects build differently; cl9 provides no
  workflow. A Pages site is public even when its repository is private.

## Consequences
+ A project can be put on GitHub with one flag, or by editing one line.
- Changing one word in a manifest can make a repository public on the next `doctor --fix`; the
  generated agent context says that this is the owner's decision.
- `doctor` makes one GitHub request per `github` project.
- beads tasks live in a local database that git ignores: they are not on GitHub.
