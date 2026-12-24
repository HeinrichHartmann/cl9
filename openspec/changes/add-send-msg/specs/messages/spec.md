## ADDED Requirements

### Requirement: send delivers text to the master session
`cl9 send "<text>"` SHALL deliver the text unchanged through the project's screen-manager adapter,
with `` (reply with `cl9 msg reply <msg-id>`) `` appended to its last line, and record
`.cl9/msgs/<msg-id>.sent` (YAML header `msg`, `date`; body the text). It SHALL print the msg id.

#### Scenario: Round trip with the fake
- **WHEN** an active tmux project's master (fake Claude) is running and `cl9 send "Brief me"` runs
- **THEN** the fake receives the line, runs `cl9 msg reply <id>`, and `cl9 msg show <id>` reports replied with the fake's text

### Requirement: send guards the master
`send` SHALL refuse, sending nothing, when the master is not running, and when the master's state
(status hook) is `working` or `blocked`, unless `--force`. An unknown state does not block.

#### Scenario: Working master
- **WHEN** the master's status file says `working`
- **THEN** `cl9 send "x"` fails naming the state, and `cl9 send --force "x"` delivers

#### Scenario: Not running
- **WHEN** no master session is running
- **THEN** `cl9 send "x"` fails with "master not running; `cl9 start`"

### Requirement: Message ids
The msg id SHALL be `$CL9_MSG_ID` when set, else `<yyyymmdd-hhmm>-<4 hex>`. `cl9 broadcast send`
SHALL set one shared `CL9_MSG_ID` for all targets and print it.

#### Scenario: Shared id
- **WHEN** `cl9 broadcast --yes send "Brief me"` runs over two running projects
- **THEN** both record the same `<id>.sent` and `cl9 broadcast msg show <id>` shows both replies

### Requirement: msg reply writes the reply file
`cl9 msg reply <id> [-f FILE] [--status done|partial|declined]` SHALL write
`.cl9/msgs/<id>.reply.md` with a YAML header (`project`, `msg`, `date`, `status`, default `done`)
and the body from FILE or stdin, atomically, replacing an earlier reply. It SHALL refuse when
`<id>.sent` does not exist.

#### Scenario: Unknown id
- **WHEN** `cl9 msg reply nope` runs and there is no `nope.sent`
- **THEN** it fails and writes nothing

### Requirement: msg ls and msg show
`cl9 msg ls` SHALL list this project's messages (id, date, sent/replied, reply status); `cl9 msg show
<id>` SHALL print whether it was sent and replied, and the reply. Both are read-only and support
`--json` (`show`: `{msg, sent, replied, status, reply}`).

#### Scenario: Missing reply
- **WHEN** a message was sent and not answered
- **THEN** `cl9 msg show <id> --json` reports `replied = false` and `reply = null`

### Requirement: broadcast knows msg subcommands
`broadcast` SHALL treat `msg ls` and `msg show` as read-only and JSON-capable, and `send` as
changing.

#### Scenario: Collect without --yes
- **WHEN** `cl9 broadcast --json msg show <id>` runs without a terminal and without `--yes`
- **THEN** it runs in every target and prints one JSON array
