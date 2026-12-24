## MODIFIED Requirements

### Requirement: send guards the master
`send` SHALL refuse, sending nothing, when the resolver reports the master not running ("master
not running; `cl9 start`"), when the lock has no terminal ("master not in a screen manager"), and
when the master's state is `working` or `blocked`, unless `--force`. The state is the first word of
the master's `.cl9/sessions/<sid>.status`; `started`, `idle` and a missing file send. Delivery goes
to the terminal named in the lock.

#### Scenario: Working master
- **WHEN** the master's status file says `working`
- **THEN** `cl9 send "x"` fails naming the state, and `cl9 send --force "x"` delivers

#### Scenario: Not running
- **WHEN** no master session is running
- **THEN** `cl9 send "x"` fails with "master not running; `cl9 start`"

#### Scenario: Master started by hand
- **WHEN** the master runs in a tmux pane cl9 did not create and holds the lock
- **THEN** `cl9 send "x"` delivers to that pane
