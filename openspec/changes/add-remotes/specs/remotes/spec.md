## ADDED Requirements

### Requirement: Remotes are names for other machines
`cl9 remote add NAME --ssh HOST` SHALL check that cl9 answers there and record it in `~/.cl9/remotes.toml`. It SHALL write nothing on the other machine. A machine without remotes
SHALL behave as before and never start ssh.

#### Scenario: No answer
- **WHEN** the host is not reached or has no cl9
- **THEN** it exits 1, says which of the two, and records nothing

### Requirement: One list
`cl9 list` SHALL show local projects and those of all remotes, asked at the same time, with the machine each is on. `--local` SHALL limit any command to this machine, and a machine
that is asked SHALL answer only for itself.

#### Scenario: Two machines name each other
- **WHEN** A and B have each other as remotes and `cl9 list` runs on A
- **THEN** each project is shown once

#### Scenario: Not reached
- **WHEN** a remote does not answer in time
- **THEN** its projects are shown from the last answer as not reached, with its time, and the others as usual

### Requirement: A command for one project anywhere
`cl9 -p PROJECT CMD` SHALL run CMD for the project whose name or beginning of the uuid fits, on the machine it is on. Exit code, output and `--json` SHALL be unchanged. If several fit,
also on different machines, it SHALL list them and run nothing.

#### Scenario: Odd arguments
- **WHEN** `cl9 -p planets send "a 'b' \$HOME; *"` runs for a project on a remote
- **THEN** the agent gets exactly that text

#### Scenario: Local project, no network
- **WHEN** the project is local and no remote can be reached
- **THEN** the command runs without waiting for them

#### Scenario: Gone
- **WHEN** the remote no longer has the uuid
- **THEN** it exits 1, says so, and nothing ran

### Requirement: What a remote answers is data
Control characters SHALL be removed from it, nothing in it SHALL be run, and a malformed answer SHALL be an error of that remote only. The SSH agent SHALL NOT be forwarded.
