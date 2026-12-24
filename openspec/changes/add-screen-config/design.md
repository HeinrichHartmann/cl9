## Context
spaces.toml fields: name, type, parent, folder, claude_session, claude_args (all already in the
manifest), direnv (7 projects), editor + agent (`[defaults]`), extra (`["caffeinate"]`, 1 project).

## Decisions
- **direnv derived, not stored**: add-broadcast's rule (`.envrc` and direnv on PATH), one helper
  `env.project_argv`; applies to master and editor.
- **No session → fresh session**: bare harness, so `start` can bring up a project never run before.
- **editor per project, no global defaults file**: the import writes the default editor into each
  manifest. A `~/.cl9/config.toml` waits for a second global setting.
- **`wrap` is argv, `editor` is a command line**: wrap composes with argv; the editor runs as a
  pane program and is only passed through to the screen manager.
- **No importer in cl9**: one-time, one portfolio; shipping it would be a compat layer. The import
  script lives in `.cl9/local/` and edits the `[screen]` table in the TOML text (adds `editor`,
  `wrap`), never `Manifest.save`, so tables the model doesn't know survive; then spaces.toml is
  moved to `~/Projects/Archived/`.
- **No standard bump**: added keys with defaults are not a format change.

## Risks / Trade-offs
- Lands after add-broadcast, which it requires.

## Open Questions
- Is the editor pane cl9's concern at all, or only the screen manager's layout? Kept, because
  restore must reproduce it and nothing else records it.
