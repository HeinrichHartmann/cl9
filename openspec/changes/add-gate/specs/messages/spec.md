## ADDED Requirements

### Requirement: Send and reply through the gate
`cl9-gate send PROJECT TEXT` SHALL do what `cl9 -p PROJECT send TEXT` does for a project of this machine, without `--force`. When the
calling project is another one, the message and the typed text SHALL name it. `cl9-gate reply ID` SHALL do what `cl9 msg reply ID` does
for the calling project, with the text from stdin.

#### Scenario: From the sandbox
- **WHEN** an agent in nono runs `cl9-gate send two "Brief me"` while two's master is idle
- **THEN** the message is recorded in two with the sender's name, typed into its terminal, and its id printed

#### Scenario: Busy
- **WHEN** two's master is working
- **THEN** it exits 1 and nothing is sent

### Requirement: A reply reaches the sender
When the message names another project as its sender, `msg reply`, also through the gate, SHALL write the reply into that project's
`.cl9/msgs/` too, and type a note into its master's terminal when it runs and is neither working nor blocked; else it is only stored.
Where writing there is refused, nothing SHALL be written. A sender that is not on this machine any more SHALL be said, and the reply kept.

#### Scenario: A sandboxed sender
- **WHEN** an agent in nono sent a message with `cl9-gate send` and the receiver replies
- **THEN** `cl9 msg show ID` of the sender shows the reply, and its idle master is told

#### Scenario: Plain cl9 in the sandbox
- **WHEN** an agent in nono runs `cl9 msg reply ID` on a message from another project
- **THEN** it exits 1, names `cl9-gate`, and nothing is written

### Requirement: Who is there through the gate
`cl9-gate list` SHALL be the `cl9 list` command, with its `--json` and `--all`, and print what it prints. It changes no project.

#### Scenario: From the sandbox
- **WHEN** an agent in nono runs `cl9-gate list --json`
- **THEN** it gets each project's name, uuid, agent state and path, as `cl9 list --json` outside gives them
