# ADR 0034: The manifest, version 7, shaped like a Kubernetes manifest

**Date**: 2027-01-02
**Status**: Proposed (owner's direction 2027-01-02; waits for the owner's go)
**Changes**: the format of `cl9.toml` (standard 6), ADR 0003 (the brief)
**Related**: `docs/principles.md` 6, 11; ADR 0026 (uuids and names)

## Context
`cl9.toml` has grown by accretion. Its top level mixes identity (`uuid`, `name`), a format number (`standard`) nobody reads as
a version, a label in disguise (`type`) and an empty `parent`. It writes every field, also the empty ones (`args = []`,
`space = ""`, `tools.cli = []`), and two that were never designed: `screen.editor` is read by nothing; `screen.wrap` prefixes
the master's command line, an accident of an early pilot. The project's purpose lives only in the hand-written `AGENTS.md`,
where cl9 cannot read it.

## Decision
1. **The shape of a Kubernetes manifest.** Top level: `apiVersion` and `kind`; then `[metadata]` (identity, purpose, labels)
   and `[spec.*]` (the modules).

   ```toml
   apiVersion = "cl9/v7"            # was `standard`
   kind = "Project"

   [metadata]
   uuid = "9172f099-…"              # identity, never changes
   name = "cl9"
   purpose = """
   The project standard and the tooling every project of the federation runs on.
   """

   [metadata.labels]                # type, status and the rest, side by side
   type = "development"
   status = "active"
   parent = "…"                     # only when it has one; advisory

   [spec.agent]
   provider = "claude"

   [spec.screen]
   manager = "herdr"

   [spec.tasks]
   provider = "github"

   [spec.storage]
   provider = "github"
   ```
2. **Defaults are not written.** A field that says the default is left out: empty `args`, `space`, `tools`, `parent`; `secrets`
   and `isolation` appear only when they are not `none`. `cl9 info --json` shows the whole resolved spec.
3. **Dropped:** `screen.editor` (never built; an editor would be a module of its own) and `screen.wrap`.
4. **The purpose is in the manifest.** `metadata.purpose` is the project's purpose, a few lines. The generated brief
   (`.cl9/AGENTS.md`, rendered by `doctor --fix`) carries it, so every agent reads it, and the UI and `cl9 list` can show it.
   The hand-written `AGENTS.md` keeps its own sections (how to work here, rules) and need not repeat the purpose.
5. **Migration.** `cl9 doctor --fix` moves a project from 6 to 7 (principle 6): renames, moves `type` and `parent` into the
   labels, drops `editor` and `wrap` (it prints what `wrap` said, if anything), leaves out defaults, and takes the purpose from
   the `## Purpose` section of `AGENTS.md` when there is one (printed; the section then stays as it is). A project on 7 is read
   only as 7: no second reader for 6 (principle 11).
6. **Committing it.** `cl9.toml` is like editor settings. In a repository with essentially one user it is committed to the
   tree. When several developers join, it leaves the tree: a project of its own holds the code repository inside it. The README
   says so.

## Later, not in this change
- `cl9 agent start -- FLAGS`: flags for the agent, for this start only.

## Consequences
- Every project is touched once by `doctor --fix`; commit `cl9.toml` afterwards.
- `cl9 doctor` on a node with an older cl9 refuses a v7 manifest ("newer than this cl9"), as with every standard before.
