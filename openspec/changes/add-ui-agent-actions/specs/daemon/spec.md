## ADDED Requirements

### Requirement: The PIN of the actions
`cl9 daemon run` SHALL take a PIN of 4 to 12 digits from `--pin` or `CL9D_PIN`, and what it starts SHALL NOT inherit the variable. `cl9 daemon install
--pin PIN` SHALL write it into the agent's file as `CL9D_PIN`, the file readable by its owner only; without `--pin` an installed PIN SHALL be
kept, `--pin ""` SHALL remove it. cl9 SHALL store it nowhere else and SHALL NOT print it. `status` SHALL say whether one is installed.

#### Scenario: Install again
- **WHEN** `cl9 daemon install --pin PIN` is followed by `cl9 daemon install`
- **THEN** the PIN is still in the agent's file

#### Scenario: Status
- **WHEN** a PIN is installed and `cl9 daemon status` runs
- **THEN** it says that one is set, not which

### Requirement: The daemon runs the actions
A stop, start or restart from the UI SHALL call what `cl9 agent` calls, in a thread of its own, one pending action per project. Stop and restart
SHALL wait for the turn (600 s) and be cancellable while they wait. Why an action failed SHALL be shown with its project, and open event streams
SHALL be told when one begins and ends. A restart of the daemon drops pending actions.

#### Scenario: Second action
- **WHEN** an action is posted for a project that has one pending
- **THEN** it is refused
