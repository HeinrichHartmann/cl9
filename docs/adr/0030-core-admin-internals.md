# ADR 0030: A project's files are core, admin or internals; each part declares its paths

**Date**: 2026-12-31
**Status**: Proposed
**Changes**: ADR 0001 (the manifest leaves `.cl9/`), 0016 (a part declares its paths), 0027 (`layout` as a migration), 0028 (what the backup takes follows from the class)
**Related**: `docs/principles.md` 3, 4, 5, 6, 12; ADR 0013 (storage), 0029 (secrets)

## Context
Three lists say where a project's files are and what happens to them: what git ignores, what a backup takes (0028 §3) and what a move carries
(0027 §4). Nothing derives them from each other. Some files are where no list expects them: under `unix-user` the tickets live in the user's
home (0022), and a tool that searches upward finds its parent's data (`cl9 init` inside a project ran `bd init` against the parent's tickets).

A project mixes files of different kinds: the product it makes, the files that run the project around it, and cl9's own machinery. They have
different audiences: code may be public while the wiki and the tickets are not. Today all of `.cl9/` is ignored, the manifest with it, so the
declared target of a project is in no history.

## Decision

### 1. Three classes
| Class | What | Stored |
|---|---|---|
| **Core** | what the project makes: source code with its tests and docs; or graphics, PDFs, a site | git; shareable, possibly public |
| **Admin** | what runs the project: the manifest, `AGENTS.md`, wiki, tasks, slides, deployment notes, integrations | committed with the project |
| **Internals** | cl9's machinery: state, pid, messages, handovers, migration records, caches | `.cl9/`, never committed |

- **Secrets** are admin by meaning and never committed: they stay in `secrets/` (0029), and the backup keeps only their names.
- **Caches and what can be built again** are internals wherever a tool puts them: neither committed, backed up nor moved (principle 5).
- **Tasks** are committed in a form git can hold: the tool's export (beads' JSONL), or they live with a provider that is storage itself (GitHub issues).
  A binary database is internal; its export is admin.

### 2. The manifest is admin: `cl9.toml` at the root
`.cl9/project.toml` moves to `cl9.toml` in the project's root, beside `pyproject.toml` and `mise.toml`, and is committed. `.cl9/` then holds
internals only and is ignored as a whole. The generated `.cl9/AGENTS.md` is internal: it is made again from the manifest.

### 3. Two layouts
**Flat (default).** Every file in its natural place in one tree, as its tool expects:
```
penny/
  cl9.toml  AGENTS.md  wiki/  slides/  secrets/  .cl9/
  pyproject.toml  penny/  tests/           # core, where there is any
```
Admin files are committed beside the core. The mix of concerns is accepted: one audience, one repository, nothing to explain. Projects without
a product, only knowledge, tasks and integrations, have no core at all.

**Split.** When core has another audience, public code or other contributors, the core moves to a folder of its own:
```
penny/                                     # the project: admin, its own repository
  cl9.toml  AGENTS.md  wiki/  slides/  secrets/  .cl9/
  src/penny/                               # core: a checkout of its own repository, ignored by the outer one
  public/                                  # core that is published, not built: graphics, PDFs
```
- The core repository stays clean: no wiki, no briefs, no messages from other agents.
- Several core repositories fit, each in its own folder below `src/`.
- Each core folder is stored, deployed and published as its part declares; the project's repository and backup do not take it.

The layout follows the type: `development` projects are split, all others flat. A project that grows a second audience changes type with
`cl9 migrate layout split` (0027: explicit, shown and asked; never a reconciliation).

### 4. Every part declares its paths
```python
class Part(ABC):
    def paths(self) -> list[Path_]: ...        # default: none

class Path_:
    path: str          # relative to the project's folder, or absolute outside it
    cls: str           # core | admin | internal | secret | cache
    outside: bool      # outside the folder: carried, rebuilt or given again (principle 4)
```
- git ignores, backup, move and the isolation's ACLs are derived from this one list and the class. A new part declares its paths and does not
  touch any of them.
- A part gives its tool the path it declared (`BEADS_DIR`, `git -C`). No tool searches upward (principle 12).
- `cl9 doctor` reports files in the folder that no part declares and that git does not track: they are in no backup and no move.

## Consequences
+ One list instead of three; backup, move and git cannot disagree.
+ A project inside another one cannot reach its parent's tickets or settings.
+ The manifest and the tickets get a history.
+ A project can start flat and split later, without a new standard.
- A migration of every project: the manifest moves, `.gitignore` changes, beads' export is committed.
- Committed tickets in a flat project are as public as its code. A public project uses GitHub issues, or splits.
- A split project has two repositories to commit to; the agent has to know which file is in which.

## Considered and rejected
- **Admin in a subfolder of the core repository** (`./project/wiki`): either it lands in the core's git, or it is ignored and has no history.
- **Both in subfolders**: two layers of folders and nothing gained over the split layout.
- **Two git directories over one worktree** (the "bare repository" of dotfiles): splits storage without folders, but neither tools nor agents
  expect it (principle 3).
- **A branch of its own for admin files**: worktrees to juggle, and the same audience as the code.
- **Admin in other storage** (a bucket, a notes service): the project would no longer be complete in its folder (principle 4).

## Open
- Which class the agent's notes and conversations get: outside, carried by backup and move today.
- Whether `public/` is its own part or part of `Storage` (Pages already publishes `site/`, ADR 0013).
