## Decisions
- **sed, not jq**: `session_id` and `hook_event_name` are extracted with `sed` from the JSON;
  enough for Claude's flat hook payload.
- **Project root**: the registered command is `sh "<root>/.cl9/hooks/status.sh"` (quoted: paths may
  contain spaces; `sh`: no executable bit needed from package data). The script writes next to
  itself (`$(dirname "$0")/../sessions`), so it works from any cwd.
- **settings merge**: JSON load, per event drop entries whose command ends in
  `.cl9/hooks/status.sh"` and add cl9's one entry, write back with `json.dumps(indent=2)`; a
  malformed file is never overwritten. The fake Claude parses exactly this layout.
- **gitignore**: `.claude/settings.local.json` is added to `.gitignore` (same supported mutation as
  `.cl9/`), so installing hooks never dirties the tree (ADR 0008).
- **Change detection**: compare the first word of the existing file; skip when equal; a missing
  file is a change.
- **e2e**: `init --session S`, start the fake with `--resume S`, so `info` finds the master's file.
- **Tests**: unit tests feed the script JSON on stdin; e2e runs the fake Claude with the installed
  hook and reads the files.

## Risks
- Hooks load only after folder trust (same as today); the fake has a trust switch for tests.
