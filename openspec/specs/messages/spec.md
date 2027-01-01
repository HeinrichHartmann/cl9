# messages Specification

## Purpose

Transport for messages to master agents and their replies: `send`, `.cl9/msgs/` files, `msg reply|ls|show`, adapter send and broadcast collection (ADR 0005 §5). cl9 owns transport, not content.

## Requirements

### Requirement: send delivers text to the master session
`cl9 send "<text>"` SHALL refuse empty text, strip trailing whitespace, refuse a msg id whose `.sent` already exists (nothing sent), append one space and the
exact clause ``(reply with `cl9-gate reply <msg-id>`)`` to the last line, deliver the result through
the project's screen-manager adapter, record `.cl9/msgs/<msg-id>.sent` (header `msg`, `date`; body
the text) and print the msg id. Multi-line text arrives as several lines; only the last carries the
clause. Run inside a project (the one of the working folder; for `cl9-gate send` the calling project), and not for that
project itself, the header also has `from` and `from-uuid`, the clause says `from <name>; ` first, and the reply is delivered
there too. Outside any project, and under `broadcast`, there is no sender.

#### Scenario: Failure before the pane is reached
- **WHEN** delivery fails before anything reached the pane
- **THEN** the `.sent` file is removed

#### Scenario: Failure after the paste
- **WHEN** the paste succeeded but a later step failed
- **THEN** `.sent` is kept and the error reports "delivery uncertain"

#### Scenario: Two-line text gets one reply
- **WHEN** `cl9 send` delivers a two-line text to the fake
- **THEN** exactly one reply file is written

#### Scenario: Round trip with the fake
- **WHEN** an active tmux project's master (fake Claude) is running and `cl9 send "Brief me"` runs
- **THEN** the fake receives the line, runs `cl9-gate reply <id>`, and `cl9 msg show <id>` reports replied with the fake's text

### Requirement: send guards the master
`send` SHALL refuse, sending nothing, when the running check reports the master not running ("master
not running; `cl9 agent start`"), when `master.pid` has no terminal ("master not in a screen manager"), and
when the master's state is `working` or `blocked`, unless `--force`. The state is the `state=` line of
`.cl9/master.pid` (`state=`); `started`, `idle` and a missing file send. Delivery goes
to the terminal named in `master.pid`.

#### Scenario: Working master
- **WHEN** `master.pid` says `state=working`
- **THEN** `cl9 send "x"` fails naming the state, and `cl9 send --force "x"` delivers

#### Scenario: Not running
- **WHEN** no master session is running
- **THEN** `cl9 send "x"` fails with "master not running; `cl9 agent start`"

#### Scenario: Master started by hand
- **WHEN** the master runs in a tmux pane cl9 did not create and holds `master.pid`
- **THEN** `cl9 send "x"` delivers to that pane

### Requirement: Message ids
The msg id SHALL be `$CL9_MSG_ID` when set, else `<yyyymmdd-hhmm>-<4 hex>` in UTC; a scheduled prompt
has `<entry>-<yyyymmdd-hhmm>` instead (`scheduled-prompts`). Every id (env
or argument) SHALL match `[A-Za-z0-9._-]+` before any file is touched. `cl9 broadcast send` SHALL
make one id, use it for all targets and print it. A guarded refusal is that target's failure; like every changing command it stops the run
unless `--keep-going`.

#### Scenario: Shared id
- **WHEN** `cl9 broadcast --yes --keep-going send "Brief me"` runs over two running projects
- **THEN** both record the same `<id>.sent` and `cl9 broadcast msg show <id>` shows both replies

### Requirement: msg reply writes the reply file
`cl9 msg reply <id> [-f FILE] [--status done|partial|declined]` SHALL write
`.cl9/msgs/<id>.reply.md` with a YAML header (`project`, `msg`, `date`, `status`, default `done`)
and the body from FILE or stdin, atomically. A further reply SHALL be added below the earlier ones, after a
line `--- <date> <status> ---`; the header's `date` and `status` are those of the latest. It SHALL refuse when
`<id>.sent` does not exist.

#### Scenario: Second reply
- **WHEN** a message is answered with "started" as `partial` and later with "finished" as `done`
- **THEN** `cl9 msg show <id>` prints both texts in that order and reports `done`

#### Scenario: Unknown id
- **WHEN** `cl9 msg reply nope` runs and there is no `nope.sent`
- **THEN** it fails and writes nothing

#### Scenario: Unsafe id
- **WHEN** `cl9 msg reply ../x` runs
- **THEN** it fails before touching any file

### Requirement: Message file format
`.sent` and `.reply.md` SHALL start with a `---` fenced header of `key: value` scalar lines, then the
body. Reply keys: `project` (manifest name), `msg`, `date` (ISO-8601 UTC), `status` (`done` |
`partial` | `declined`). cl9 reads and writes it with a minimal parser; no YAML dependency.

#### Scenario: Header
- **WHEN** `cl9 msg reply m1 --status partial` writes a reply
- **THEN** the file starts with `---`, has `status: partial` and `msg: m1`, then `---` and the body

### Requirement: msg ls and msg show
`cl9 msg ls` SHALL list this project's messages sorted by id (id, date, replied, reply status);
`cl9 msg show <id>` SHALL print whether it was sent and replied, and the reply. Both are read-only
and accept `--json` after their arguments (`ls`: array of `{msg, date, replied, status}`; `show`:
`{msg, sent, replied, status, reply}`).

#### Scenario: Missing reply
- **WHEN** a message was sent and not answered
- **THEN** `cl9 msg show <id> --json` reports `replied = false` and `reply = null`

### Requirement: broadcast knows msg subcommands
`broadcast` SHALL treat `msg ls` and `msg show` as read-only and JSON-capable, and `send` as
changing. `msg reply` is changing and has no JSON.

#### Scenario: Only the sandbox's screen manager
- **WHEN** `send` runs in e2e
- **THEN** it uses only `tmux -L $CL9_TMUX` or `$CL9_HC`, and the e2e suite fails fast if `CL9_TMUX` is unset

#### Scenario: Collect without --yes
- **WHEN** `cl9 broadcast --json msg show <id>` runs without a terminal and without `--yes`
- **THEN** it runs in every target and prints one JSON array
