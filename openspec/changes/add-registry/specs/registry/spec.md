## ADDED Requirements

### Requirement: Import
`cl9 registry import LOCATION…` SHALL add the projects it finds: a project's folder, every project a pattern fits, or for `ssh://server` all projects in that machine's own registry.
It SHALL show the new ones and add none before the owner agreed on a terminal or with `--yes`. It SHALL change nothing in the projects or on the other machine. A known
project at another location SHALL be offered as a change of location; others that are known SHALL be left as they are.

#### Scenario: A pattern the shell expands
- **WHEN** `cl9 registry import ~/Projects/*` runs, and only two of five folders are projects
- **THEN** it offers the two and says that three were passed over

#### Scenario: A machine
- **WHEN** `cl9 registry import ssh://server` runs twice, with a new project there in between
- **THEN** the second time only the new one is offered

#### Scenario: Not a project
- **WHEN** the only location is a folder without a manifest
- **THEN** it exits 1 and says so

#### Scenario: No answer
- **WHEN** the machine is not reached or has no cl9
- **THEN** it exits 1, says which of the two, and adds nothing from it

#### Scenario: Two places
- **WHEN** the uuid is registered at another place that still has it
- **THEN** it is reported with both places and not added

### Requirement: Registries are not synchronized
The registry SHALL change only by commands on its own machine. Except for `cl9 registry import ssh://server`, cl9 SHALL NOT read another machine's registry, and SHALL NOT change a
location or mention projects because of what is in it.

#### Scenario: New project there
- **WHEN** a project was made on another machine and `cl9 list` or `cl9 registry refresh` runs here
- **THEN** it does not appear, and the registry is as before

#### Scenario: Not registered there
- **WHEN** a project was imported by its folder and is not in its own machine's registry
- **THEN** `cl9 list` and `cl9 -p` work for it

### Requirement: Registry list
`cl9 registry list` SHALL show name, uuid, location and last seen of every entry, with `--json` too, and SHALL contact nobody. Last seen SHALL be updated at every contact with a project,
whichever command makes it.

#### Scenario: Contact by a command
- **WHEN** `cl9 -p planets info` has reached the project
- **THEN** `cl9 registry list` shows that time for it

### Requirement: Registry refresh
`cl9 registry refresh` SHALL check for every entry that its machine is reached, that the project with that uuid is at its location, and that its folder can be listed, and then update
last seen. It SHALL name every project that fails and why, exit 1 if there is one, and change nothing else.

#### Scenario: One machine is off
- **WHEN** one of two machines is not reached
- **THEN** its projects are named as not reached and keep their time, the others get a new one, and it exits 1

#### Scenario: Folder closed
- **WHEN** the folder of a project cannot be listed
- **THEN** that is said, and its time stays

### Requirement: Init anywhere
`cl9 init LOCATION` SHALL make the project on the machine the location names, with that machine's cl9, and register it there and here. When only the last folder of the path is missing
it SHALL be made.

#### Scenario: On a server
- **WHEN** `cl9 init ssh://server/~/math -t research` runs
- **THEN** both machines list it with the same uuid, here with the absolute path

### Requirement: One list
`cl9 list` SHALL show all projects of the registry with the machine each is on, asking the machines at the same time. `--local` SHALL limit any command to this machine, and a machine
that is asked SHALL answer only for its own folders. Without entries elsewhere cl9 SHALL behave as before and never start ssh.

#### Scenario: Two machines know each other
- **WHEN** A and B have imported each other's projects and `cl9 list` runs on A
- **THEN** each project is shown once

#### Scenario: Not reached
- **WHEN** a machine does not answer in time
- **THEN** its projects are shown as not reached, with the time they were last seen, and the others as usual

### Requirement: A command for one project anywhere
`cl9 -p PROJECT CMD` SHALL run CMD for the one project in the registry that fits, on the machine it is on. Exit code, output and `--json` SHALL be unchanged. If several fit, it SHALL
list them and run nothing.

#### Scenario: Odd arguments
- **WHEN** `cl9 -p planets send "a 'b' \$HOME; *"` runs for a project on another machine
- **THEN** the agent gets exactly that text

#### Scenario: Local project, no network
- **WHEN** the project is local and no machine can be reached
- **THEN** the command runs without waiting

#### Scenario: Not at its location
- **WHEN** the folder is gone, or another project is there
- **THEN** it exits 1, says so and names `cl9 registry import`, nothing ran, and the entry is as before

### Requirement: Entries go when the project is gone
`cl9 global doctor --fix --yes` SHALL remove an entry elsewhere only when its machine was reached and the project is not at its location. There is no command to remove an entry.

#### Scenario: Machine off
- **WHEN** the machine is not reached
- **THEN** the entry stays

### Requirement: What another machine answers is data
Control characters SHALL be removed from it, nothing in it SHALL be run, and a malformed answer SHALL be an error of that machine only. The SSH agent SHALL NOT be forwarded.

#### Scenario: Control characters
- **WHEN** another machine answers with a name that has control characters
- **THEN** they are removed before it is shown
