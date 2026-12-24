## Why
`~/Projects/spaces.toml` is a hand-kept registry that duplicates the manifests (name, type,
parent, folder, session, args) and holds the few facts a restore needs that manifests lack:
the editor pane, launch wrappers (`caffeinate`) and the space. ADR 0005 §3: move those into the
manifest's `[screen]` and retire spaces.toml, so `cl9 start` (next change) reads only manifests.

## What Changes
- `[screen]` gets `editor` (command for the editor pane, empty = no editor pane) and `wrap`
  (argv prefix for the master session, e.g. `["caffeinate", "-i"]`). `manager` and `space` stay.
- `direnv` is not stored: the project-environment rule from add-broadcast applies (`direnv exec
  <root>` when `.envrc` exists and `direnv` is on PATH), to the master and the editor alike.
- `Manifest.launch_argv()`: `[*wrap, (direnv exec <root>), *master]` where master is the resume
  command, or the bare harness (a fresh session) when there is no session; the one place that
  builds the master's command line. `start` adapters use it.
- `cl9 info` shows the screen fields.
- Missing keys read as defaults: no standard bump, no migration.
- spaces.toml is retired by a one-time import done outside cl9 (a throwaway script run by the
  guardian session over the owner's portfolio, with the owner's go); cl9 ships no importer. The
  script edits the `[screen]` table in the TOML text (as migrations do), never `Manifest.save`.

Out of scope: starting anything (`cl9 start`), Herdr space/tab ids (assigned at start, not
config), a global defaults file.

## Capabilities
### New Capabilities
- `screen-config`: `[screen]` fields and the master launch command line.

### Modified Capabilities
- none.

## Impact
`manifest.py` (fields, parse, `to_toml`, `launch_argv`, `problems`), `cli.py` (`init --editor`, `info`), docs/design.md, skill text.
**Requires add-broadcast** (`info`, `env.project_argv`).
