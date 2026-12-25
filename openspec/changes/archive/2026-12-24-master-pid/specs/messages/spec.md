## MODIFIED Requirements

### Requirement: send guards the master
`send` SHALL refuse, sending nothing, when the running check reports the master not running ("master
not running; `cl9 start`"), when `master.pid` has no terminal ("master not in a screen manager"), and
when the master's state is `working` or `blocked`, unless `--force`. The state is the `state=` line of
`.cl9/master.pid` (`state=`); `started`, `idle` and a missing file send. Delivery goes
to the terminal named in `master.pid`.

#### Scenario: Working master
- **WHEN** `master.pid` says `state=working`
- **THEN** `cl9 send "x"` fails naming the state, and `cl9 send --force "x"` delivers

#### Scenario: Not running
- **WHEN** no master session is running
- **THEN** `cl9 send "x"` fails with "master not running; `cl9 start`"

#### Scenario: Master started by hand
- **WHEN** the master runs in a tmux pane cl9 did not create and holds `master.pid`
- **THEN** `cl9 send "x"` delivers to that pane
