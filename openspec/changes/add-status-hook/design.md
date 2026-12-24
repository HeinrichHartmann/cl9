## Decisions
- **sed, not jq**: `session_id` and `hook_event_name` are extracted with `sed` from the JSON;
  enough for Claude's flat hook payload.
- **Project root**: the registered command is the absolute path of `.cl9/hooks/status.sh`; the
  script writes next to itself (`$(dirname "$0")/../sessions`), so it works from any cwd.
- **settings merge**: JSON load, add cl9's entries (matched by command path) per event, write back
  with 2-space indent; a malformed file is reported, never overwritten.
- **Change detection**: compare the first word of the existing file; skip when equal.
- **Tests**: unit tests feed the script JSON on stdin; e2e runs the fake Claude with the installed
  hook and reads the files.

## Risks
- Hooks load only after folder trust (same as today); the fake has a trust switch for tests.
