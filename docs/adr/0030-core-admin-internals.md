# ADR 0030: A project's files are core, admin or internals; flat by default

**Date**: 2026-12-31
**Status**: Accepted 2026-12-31; partly built (`openspec/changes/archive/2026-12-31-add-snapshot-export`): the manifest at the root and the snapshot of the folder. Not built: committing beads' export (§2), declared paths (§4), nested (§5). The excludes are `.resticignore` (0031 §6), not `[backup] exclude` or `rebuilt`
**Changes**: ADR 0001 (the manifest leaves `.cl9/`), 0016 (a part declares its paths), 0028 (the backup takes the folder, minus excludes)
**Related**: `docs/principles.md` 3, 4, 5, 13; ADR 0013 (storage), 0029 (secrets)

## Context
A project mixes files of different kinds: the product it makes, the files that run the project around it, and cl9's own machinery. They can
have different audiences: code may be public while the wiki and the tickets are not. Today all of `.cl9/` is ignored, the manifest with it,
so the declared target of a project is in no history. And a tool that searches upward finds its parent's data: `cl9 init` inside a project
ran `bd init` against the parent's tickets.

The aim is the simplest model that holds, with one way to refine it later.

## Decision

### 1. Three classes
| Class | What |
|---|---|
| **Core** | what the project makes: source code with its tests and docs; graphics, PDFs, a site |
| **Admin** | what runs the project: the manifest, `AGENTS.md`, wiki, tasks, slides, deployment notes, integrations |
| **Internals** | cl9's machinery: state, pid, messages, handovers, migration records; and caches, wherever a tool puts them |

The classes name a file's concern. They do not, for now, decide where it is stored.

### 2. Flat is the default: one tree, one git repository
Every file is in its natural place, as its tool expects. The folder is a git repository, and admin files are committed beside the core:
```
penny/
  cl9.toml  AGENTS.md  wiki/  slides/  secrets/  .cl9/
  pyproject.toml  penny/  tests/           # core, where there is any
```
- **The mix of concerns is accepted.** For most projects it is the sweet spot: one repository, one history, nothing to explain.
- **The manifest is admin**: `.cl9/project.toml` moves to `cl9.toml` at the root, beside `pyproject.toml` and `mise.toml`, and is committed.
  `.cl9/` holds internals only and stays ignored as a whole.
- **Secrets** stay in `secrets/`, never committed (0029). **Tasks** are committed as the tool's export (beads' JSONL), or live with GitHub issues.
- **When some of it should not be public**, it goes to GitHub first: issues, a private wiki. The repository stays clean, and no other layout is needed.

### 3. Backup is the folder
A backup (0028) takes the whole project folder, with every git repository in it, minus excludes for what can be built again:
`node_modules`, `.venv`, `.terraform`, caches. restic deduplicates; when a backup gets large, the excludes are extended, learning from what
other projects leave out. There is no split by class.

### 4. Parts declare their paths
```python
class Part(ABC):
    def paths(self) -> list[Path_]: ...        # default: none

class Path_:
    path: str          # relative to the project's folder, or absolute outside it
    cls: str           # core | admin | internal
    rebuilt: bool      # can be made again: excluded from backups and moves
```
- A part gives its tool the path it declared (`BEADS_DIR`, `git -C`). No tool searches upward (principle 13).
- The excludes of backups and moves come from `rebuilt`, together with `[backup] exclude`.

### 5. Later: nested, when storage and versioning part
Not built now. When a project keeps much locally that must not be public, versioning and storage are separated:
```
penny/                                     # the project: snapshotted by the backup, not versioned
  cl9.toml  AGENTS.md  wiki/  slides/  secrets/  .cl9/
  src/penny/                               # core: a checkout of its own repository, versioned, on GitHub
  src/penny-site/                          # several core repositories fit
```
- Core is versioned, with git and GitHub's collaboration. Losing code is serious.
- Admin is snapshotted to a bucket (restic on S3 or B2), not versioned. Losing a ticket is not.
- A project moves there with a migration of its storage (0027). Until a project needs it, nothing in cl9 knows a layout.

## Consequences
+ One rule for most projects; nothing branches on a layout.
+ The manifest and the tickets get a history.
+ A project inside another one cannot reach its parent's tickets or settings.
- A migration of every project: the manifest moves, `.gitignore` changes, beads' export is committed.
- In a flat project, committed tickets and wiki are as public as the code.

## Considered and rejected
- **A layout as a concept now** (flat or nested, known to backup, move and git): every part would need both places; too much for what is needed.
- **Admin in a subfolder of the core repository** (`./project/wiki`): either it lands in the core's git, or it is ignored and has no history.
- **Two git directories over one worktree** (the "bare repository" of dotfiles), or **a branch of its own for admin files**: neither tools nor
  agents expect them (principle 3).

## Open
- Which class the agent's notes and conversations get: outside the folder, carried by backup and move today.
- Whether `public/`, core that is published rather than built, is its own part or part of `Storage` (Pages publishes `site/`, ADR 0013).
