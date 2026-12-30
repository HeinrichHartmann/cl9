## ADDED Requirements

### Requirement: Import
`cl9 registry import LOCATION…` SHALL add the projects it finds: a project's folder, every project a pattern fits, or for `ssh://server` all projects in that machine's own registry.
It SHALL show the new ones and add none before the owner agreed on a terminal or with `--yes`. It SHALL change nothing in the projects or on the other machine. Known projects SHALL be
left as they are, except for a new location.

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

#### Scenario: Moved on its machine
- **WHEN** the project has another folder there by now
- **THEN** the command runs, and the next `cl9 list` corrects the location

#### Scenario: Gone
- **WHEN** the machine no longer has the uuid
- **THEN** it exits 1, says so, and nothing ran

### Requirement: Entries go when the project is gone
`cl9 global doctor --fix --yes` SHALL remove an entry elsewhere only when its machine was reached and does not have the project. There is no command to remove an entry.

#### Scenario: Machine off
- **WHEN** the machine is not reached
- **THEN** the entry stays

### Requirement: What another machine answers is data
Control characters SHALL be removed from it, nothing in it SHALL be run, and a malformed answer SHALL be an error of that machine only. The SSH agent SHALL NOT be forwarded.
