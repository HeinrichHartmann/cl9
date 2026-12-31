# registry Specification

## Purpose

What a machine knows of projects: facts, the state read from them, and who registers (ADR 0031 §7).

## Requirements

### Requirement: The state is read from facts
The registry SHALL keep per project its uuid, name, location and last observation (found or not there, with the time), and per node whether
it is retired. A project's state SHALL be derived: active when last found at its location on a node not retired; stopped when last observed as
not there or its node is retired; unknown when its node did not answer. No command SHALL set a state directly.

#### Scenario: A folder removed by hand
- **WHEN** a registered local project's folder is deleted with `rm -rf` and `cl9 registry refresh` runs
- **THEN** the entry is still there, reads as stopped, and `cl9 list` no longer shows it unless `--all`

#### Scenario: A node that does not answer
- **WHEN** `cl9 registry refresh` cannot reach a node
- **THEN** none of its entries change, and `cl9 list` shows them as not reached since the last time they were seen

#### Scenario: A folder that may not be looked at
- **WHEN** `cl9 registry refresh` cannot tell whether a project is in its folder, for lack of permission
- **THEN** the entry does not change, and `refresh` says that it could not be looked at

### Requirement: Retire and forget
`cl9 registry retire ssh://NODE` SHALL record that the node is gone; its projects SHALL read as stopped and stay known. `cl9 registry forget UUID`
SHALL remove that project's entry. Neither SHALL touch any project's files.

#### Scenario: A deleted node
- **WHEN** `cl9 registry retire ssh://agents@server` runs and one of its projects is then imported here
- **THEN** that project is active at its new location, and the node's other projects read as stopped

#### Scenario: A project imported from a retired node
- **WHEN** a project is imported from a retired node
- **THEN** the node is no longer retired, and its other projects are noted as not there until `refresh` finds them

### Requirement: One active location
When one uuid is active at two locations, `cl9 list` and `cl9 doctor` SHALL report it as an error and cl9 SHALL NOT choose one.

#### Scenario: A clone imported while the original runs
- **WHEN** a clone of an active project is imported elsewhere
- **THEN** `cl9 list` shows both locations with the error

### Requirement: Only init and import register
No command other than `cl9 init` and `cl9 import` SHALL add an entry. A command run in an unregistered folder that has `cl9.toml` SHALL say so
and name `cl9 import .`.

#### Scenario: An archive copy
- **WHEN** `cl9 doctor` runs in a copy of a project inside an archive folder
- **THEN** no entry is added, and the output names `cl9 import .`
