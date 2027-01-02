# ADR 0034: The layout of `cl9.toml` (version 7), after Kubernetes manifests

**Date**: 2027-01-02
**Status**: Accepted 2027-01-02
**Changes**: the format of `cl9.toml` (standard 6), ADR 0003 (the brief)
**Related**: `docs/principles.md` 3, 6, 11; ADR 0016 (parts and providers), ADR 0026 (uuids and names); issue #229

## Context
`cl9.toml` has grown by accretion. Its top level mixes identity (`uuid`, `name`), a format number (`standard`) nobody reads as
a version, a label in disguise (`type`) and an empty `parent`. It writes every field as a value, also the empty ones
(`args = []`, `space = ""`, `tools.cli = []`), so a reader cannot tell a choice from a default. Two fields were never designed:
`screen.editor` is read by nothing; `screen.wrap` prefixes the master's command line, an accident of an early pilot. The
project's purpose lives only in the hand-written `AGENTS.md`, where cl9 cannot read it.

## Decision

### 1. Inspiration: Kubernetes manifests, their names reused
A manifest that people already know how to read (principle 3: reuse, do not invent). Where Kubernetes has a word, cl9 uses it:

| Kubernetes | cl9 | Holds |
|---|---|---|
| `apiVersion` | `apiVersion = "cl9/v7"` | the format's version (was `standard`) |
| `kind` | `kind = "Project"` | what this manifest describes; `Project` is the only kind for now |
| `metadata.name`, `metadata.uid` | `metadata.name`, `metadata.uuid` | the name, the owner's to change; the identity, never changed (ADR 0026) |
| `metadata.labels` | `metadata.labels` | `type`, `status`, `parent` and the project's own: all selectable with `broadcast -l` |
| `metadata.annotations` | `metadata.purpose` | the project's purpose; cl9's one annotation for now, named for what it is |
| `spec` | `[spec.MODULE]` | one table per project module (ADR 0016's parts): `agent`, `screen`, `tasks`, `storage`, `secrets`, `isolation`, `snapshot`, `tools` |
| `status` | none in the file | observed state stays out of the manifest: `.cl9/state.json`, `cl9 info` |

### 2. Values are choices; defaults are comments
A value in the file is a choice someone made. A default is not written as a value; the file `cl9 init` writes shows it as a
comment, with the options, so the file documents itself and a reader sees what can be set:

```toml
# [spec.isolation]
# provider = "nono"       # none (default) | nono | unix-user
```

`doctor --fix` keeps these comments and never turns them into values. `cl9 info --json` shows the whole resolved spec,
defaults included.

### 3. The purpose is in the manifest
`metadata.purpose`, a few lines. The generated brief (`.cl9/AGENTS.md`, rendered by `doctor --fix`) carries it, so every
agent reads it; the UI and `cl9 list` can show it. The hand-written `AGENTS.md` keeps what cl9 cannot generate: how to work
here, and the rules.

### 4. Dropped
`screen.editor` (never built; an editor would be a module of its own) and `screen.wrap`.

### 5. TOML now, YAML later
The format is TOML. The layout is chosen so that a YAML form (`cl9.yaml`) can follow later with the same tree, as Kubernetes
users would write it; a project then has one of the two, never both. Not built now.

### 6. Migration
`cl9 doctor --fix` moves a project from 6 to 7 (principle 6): renames, moves `type` and `parent` into the labels, drops
`editor` and `wrap` (printing what `wrap` said, if anything), writes defaults as comments, and takes the purpose from the
`## Purpose` section of `AGENTS.md` when there is one (printed; the section stays). A project on 7 is read only as 7: there is
no second reader for 6 (principle 11).

### 7. Committing it
`cl9.toml` is like editor settings. In a repository with essentially one user, it is committed to the tree. When several
developers join, it leaves the code repository: a project of its own holds the repository inside it.

## Examples

**The least a project needs** (a folder of notes, no git):

```toml
apiVersion = "cl9/v7"
kind = "Project"

[metadata]
uuid = "3f0c2a9e-5b7d-4c61-9a1e-0d2f6b8c4e17"
name = "notes"

[metadata.labels]
type = "project"
```

**A development project on GitHub** (cl9 itself):

```toml
apiVersion = "cl9/v7"
kind = "Project"

[metadata]
uuid = "9172f099-8cf6-4a5e-a7c8-35881f4bbe32"
name = "cl9"
purpose = """
The project standard and the tooling every project of the federation runs on: the cl9 CLI, the skill and the web UI.
"""

[metadata.labels]
type = "development"          # development | project | domain | operations | research | publishing
status = "active"             # active | inactive: `cl9 activate`, `cl9 deactivate`

[spec.agent]
provider = "claude"           # claude | opencode
# args = ["--model", "opus"]  # its flags at every start

[spec.screen]
manager = "herdr"             # herdr | tmux | none
# space = "cl9"               # the Herdr space's name; default: the project's name

[spec.tasks]
provider = "github"           # github | beads | todoist | linear | none

[spec.storage]
provider = "github"           # github | git | none
# visibility = "public"
# pages = true                # publish site/ to GitHub Pages
```

**A sandboxed personal assistant with secrets and backups**, reporting to another project:

```toml
apiVersion = "cl9/v7"
kind = "Project"

[metadata]
uuid = "316a8d42-77e1-4f0b-b2a9-6c5d1e9f0a33"
name = "assistant"
purpose = """
Mail, calendar, invoices and notes of the owner's household: drafts, reminders, filing.
"""

[metadata.labels]
type = "domain"
status = "active"
parent = "mayor"              # advisory: who it reports to

[spec.agent]
provider = "claude"

[spec.tasks]
provider = "beads"

[spec.storage]
provider = "git"

[spec.secrets]
provider = "envdir"           # one file each in secrets/

[spec.isolation]
provider = "nono"             # none | nono | unix-user
# preset = "global-read"      # macOS: read everything, write the project

[spec.snapshot]
provider = "restic"
location = "s3:https://s3.example.com/backups"   # default: the node's [snapshot] location

[spec.tools]
cli = ["gh", "jq"]            # must be on PATH inside the sandbox
```

## Later, not in this change
- `cl9 agent start -- FLAGS`: flags for the agent, for this start only (#230).
- `cl9.yaml` (§5).

## Consequences
- Every project is touched once by `doctor --fix`; commit `cl9.toml` afterwards.
- An older cl9 does not know v7: it finds no `standard` and misreads the file (standard 0, no name), and its `import DIR` could write it back in the old format. So update cl9 on a machine before `doctor --fix` migrates its projects, and never run an older cl9 on a v7 project. Later formats carry `apiVersion`, which a cl9 from v7 on refuses when it is newer.
- The README shows one annotated example, the second one above.
