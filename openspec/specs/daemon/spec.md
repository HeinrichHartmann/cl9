# daemon Specification

## Purpose

`cl9d`, the one process that serves the web UI for all projects and sends scheduled prompts: how it runs, is installed and where it
listens (ADR 0018).

## Requirements

### Requirement: One process for the UI and the schedule
`cl9 daemon run` SHALL serve the web UI for all projects and run the scheduler until it is interrupted. A failing round SHALL be
logged and MUST NOT end the UI or later rounds, also when the log itself cannot be written.

#### Scenario: Both work
- **WHEN** `cl9 daemon run` is started and an entry becomes due
- **THEN** the UI answers and the prompt is sent

#### Scenario: Disk full
- **WHEN** neither the state nor the log can be written for one round
- **THEN** the next round runs

#### Scenario: Stopped
- **WHEN** the process gets SIGTERM
- **THEN** it ends within a few seconds and its lock is free

### Requirement: One daemon per CL9_HOME
A second `cl9 daemon run` with the same `CL9_HOME` SHALL refuse to start. `cl9 global ui` SHALL send no prompts and
needs no lock.

#### Scenario: Second daemon
- **WHEN** a daemon runs and another one is started
- **THEN** the second exits with an error, and the first goes on

### Requirement: Installed as a launchd agent
On macOS `cl9 daemon install` SHALL write the agent's file, load it, and replace an earlier one;
`uninstall` SHALL unload and remove it; `status` SHALL say whether it is installed, whether a daemon runs, where it is to listen and when its last round was. launchd
SHALL start it at login and again when it ends, with a limit of 4096 open files. It SHALL run through the user's login shell. On other systems
`install` SHALL refuse and name `cl9 daemon run`.

#### Scenario: Install twice
- **WHEN** `cl9 daemon install` runs twice
- **THEN** there is one agent

#### Scenario: Port in use
- **WHEN** `install` runs while a UI started by hand has the port
- **THEN** it installs the agent and says that the UI will be served once the port is free

#### Scenario: Uninstall when not installed
- **WHEN** `cl9 daemon uninstall` runs and nothing is installed
- **THEN** it says so and exits 0

### Requirement: The addresses are configured
The daemon SHALL listen on each address of `listen` in `$CL9_HOME/daemon.toml`, on its `port`; by default on `127.0.0.1` and 8790.
`listen` SHALL be a list of IP addresses. cl9 SHALL never write the file. An address that means all of them (`0.0.0.0`, `::`), an
unknown key or a wrong value SHALL be refused by `run` and `install`, with the reason.

#### Scenario: Two addresses
- **WHEN** `listen` has two addresses of the machine
- **THEN** the UI answers on both, and not on a third one

#### Scenario: All addresses
- **WHEN** `listen` has `0.0.0.0`
- **THEN** `cl9 daemon run` and `cl9 daemon install` refuse and say why

### Requirement: An address that is not available
An address that cannot be bound, because the port is taken or the address is not there, SHALL be logged and tried again later.
It SHALL hold up neither the other addresses nor the prompts.

#### Scenario: Private network not up yet
- **WHEN** one address does not exist when the daemon starts
- **THEN** the UI answers on the other one, prompts are sent, and the missing address is served once it exists

#### Scenario: Port taken
- **WHEN** a UI started by hand has the port when the daemon starts, and is stopped later
- **THEN** prompts are sent meanwhile, and the daemon's UI answers after that

### Requirement: The daemon's log is bounded
`daemon.log` in the cache folder SHALL be kept to about 1 MB, with one earlier file, also while the daemon runs for months.

#### Scenario: Log full
- **WHEN** the log exceeds 1 MB
- **THEN** its content moves to `daemon.log.1`, replacing an earlier one, and the daemon goes on writing to `daemon.log`
