## ADDED Requirements

### Requirement: One command for changes that carry data
`cl9 migrate WHAT TARGET` SHALL carry out the migrations cl9 knows, and refuse others with a list of those. `doctor` SHALL NOT carry out any of them, with no option; when the
manifest asks for an isolation that is not set up, it SHALL name the command.

#### Scenario: Unknown pair
- **WHEN** `cl9 migrate tasks linear` runs
- **THEN** it exits 1, lists the known migrations, and nothing has changed

### Requirement: Nothing without a yes
It SHALL print what comes along, what does not, and every command that needs root, and SHALL change nothing before the owner agreed on a terminal. When cl9 was started as root it
SHALL NOT ask.

#### Scenario: No terminal
- **WHEN** it runs without a terminal and not as root
- **THEN** it prints the plan, exits 1, and nothing has changed

### Requirement: The agent hands over
When the agent runs and a new conversation will begin, it SHALL be asked to write `.cl9/handover.md`, and be stopped only after it replied. A busy or blocked agent SHALL NOT be
interrupted without `--force`; `--no-handover` SHALL skip the request. The generated brief SHALL tell agents to read that file first. The migration SHALL NOT run from inside the
project's own agent.

#### Scenario: No answer
- **WHEN** the agent does not reply in time
- **THEN** the migration ends with exit 1, the agent still runs, and nothing has moved

### Requirement: An interrupted migration can go on
While a migration is unfinished, the agent SHALL NOT start, `doctor` SHALL report it, and another migration SHALL be refused. The same command SHALL go on where it was and make
nothing twice. The source SHALL stay, except for a rename on the same disk.

#### Scenario: Interrupted between two tickets
- **WHEN** moving tickets stops after 3 of 5 and the command runs again
- **THEN** there are 5 issues, and the manifest names the new provider

### Requirement: Isolation
`cl9 migrate isolation unix-user` SHALL set up the project's user as the isolation specification says. `cl9 migrate isolation none --to PATH` SHALL move the project back to the
operator, into PATH, and keep the user's account.

#### Scenario: There and back
- **WHEN** a project gets a user of its own and goes back
- **THEN** its files belong to the operator at PATH, the index names PATH, and the uuid is the same

### Requirement: Tasks to GitHub
`cl9 migrate tasks github` SHALL create an issue for every task, closed ones too, with title, text, comments, labels, priority, state and dependencies. It SHALL verify them before
it changes the manifest, and leave the old store. What cannot be represented SHALL be in the plan. For a public repository it SHALL say how many tickets become public and refuse
without `--public`.

#### Scenario: Public repository
- **WHEN** the repository is public and `--public` is missing
- **THEN** no issue is created

### Requirement: Location
`cl9 migrate location TARGET` SHALL move the project to a path on this machine, or with `ssh://SERVER[/PATH]` to another machine, and with `-p` fetch it from one. It SHALL carry
uncommitted work, local tickets and the agent's memory, keep uuid and name, verify the copy by checksums, and say what does not come along. It SHALL refuse a target that lacks what
the project needs or its isolation, or where something is already. A move SHALL have a random id, made where the command is typed at the first yes and kept there and
in the records at both ends; a step with another id than the record's SHALL be refused. A source that is marked moved SHALL NOT be copied to a free target again.
Until it is marked moved, `cl9 migrate location --give-up` in the source (or with `-p`) SHALL end the move. The plan SHALL show what runs at another machine
(isolation, the agent provider with its arguments, `screen.wrap`) and whether the agent is started there; what it does not say SHALL NOT be done.

#### Scenario: To another machine
- **WHEN** a project moves to another machine
- **THEN** that machine lists it with the same uuid, here it is registered at the new location, and `cl9 doctor --fix` in the old folder does not register it again

#### Scenario: Never two agents
- **WHEN** the connection breaks at any moment
- **THEN** the agent can start on at most one of the two machines

#### Scenario: Damaged copy
- **WHEN** a file at the target differs from the source
- **THEN** nothing is switched, and the project stays registered at the source

#### Scenario: Wrong machine
- **WHEN** a move was typed on one machine and a command with the same target is typed on another, such as the source
- **THEN** nothing is moved, and the message says to run it again on the machine where it was typed, with no command to type here

#### Scenario: Two at once
- **WHEN** a second run begins while one goes on, on the same machine or fetching from a second one
- **THEN** it is refused, and only a copy that was verified is ever registered

#### Scenario: A step left over from a broken run
- **WHEN** a step of an earlier run goes on after another run has continued the move
- **THEN** it removes and changes no record that is not its own, and nothing that is switched

#### Scenario: An agent cl9 does not see
- **WHEN** a terminal of the project is open and no agent is known
- **THEN** the move is refused before the yes, and nothing is switched

#### Scenario: Giving up
- **WHEN** an unfinished move is given up before the source is marked moved
- **THEN** its record is removed, the agent can start at the source, the unfinished copy is named, and a run still going on stops without switching

#### Scenario: No giving up after the switch
- **WHEN** the source is marked moved
- **THEN** `--give-up` is refused, and the same command finishes the move
