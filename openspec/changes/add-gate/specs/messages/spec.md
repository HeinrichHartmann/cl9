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
