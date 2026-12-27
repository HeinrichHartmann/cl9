## MODIFIED Requirements

### Requirement: Settings entry format
Each cl9 entry SHALL have exactly this shape, written 2-space indented with one key per line (the
fake Claude parses it):
`{"hooks": {"<Event>": [{"hooks": [{"type": "command", "command": "exec sh \"<root>/.cl9/hooks/status.sh\""}]}]}}`.
cl9's entries are recognised by a command ending in `.cl9/hooks/status.sh"`; an entry with a wrong
root or without `exec` is replaced, never duplicated. A malformed settings file is never overwritten: `doctor --fix`
and `init` fail at that step and leave the file as it is.

#### Scenario: Master on Linux
- **WHEN** Claude runs the hook through dash
- **THEN** `master.pid` names Claude's own pid and `cl9 send` reaches the session

#### Scenario: Malformed settings
- **WHEN** `.claude/settings.local.json` is not valid JSON
- **THEN** `doctor --fix` reports it and stops without changing the file
