## ADDED Requirements

### Requirement: One process for the UI and the schedule
`cl9 daemon run [--host] [--port]` SHALL serve the web UI for all projects (default `127.0.0.1:8790`) and run the
scheduler until it is interrupted. A failing round SHALL be logged and MUST NOT end the UI or later rounds. When the
port is taken, on this or on all addresses, it SHALL say so, run the scheduler all the same, and try the port again later.

#### Scenario: Both work
- **WHEN** `cl9 daemon run` is started and an entry becomes due
- **THEN** the UI answers and the prompt is sent

#### Scenario: Port taken
- **WHEN** a UI started by hand has the port when the daemon starts, and is stopped later
- **THEN** prompts are sent meanwhile, and the daemon's UI answers after that

#### Scenario: Stopped
- **WHEN** the process gets SIGTERM
- **THEN** it ends within a few seconds and its lock is free

### Requirement: One daemon per CL9_HOME
A second `cl9 daemon run` with the same `CL9_HOME` SHALL refuse to start. `cl9 global ui` SHALL send no prompts and
needs no lock.

#### Scenario: Second daemon
- **WHEN** a daemon runs and another one is started on a different port
- **THEN** the second exits with an error, and the first goes on

### Requirement: Installed as a launchd agent
On macOS `cl9 daemon install [--host] [--port]` SHALL write the agent's file, load it, and replace an earlier one;
`uninstall` SHALL unload and remove it; `status` SHALL say whether it is installed, whether a daemon runs and when its last round was. launchd
SHALL start it at login and again when it ends. It SHALL run through the user's login shell. On other systems
`install` SHALL refuse and name `cl9 daemon run`.

#### Scenario: Install twice
- **WHEN** `cl9 daemon install` runs twice, the second time with another port
- **THEN** there is one agent, with the second port

#### Scenario: Port in use
- **WHEN** `install` runs while a UI started by hand has the port
- **THEN** it installs the agent and says that the UI will be served once the port is free

#### Scenario: Uninstall when not installed
- **WHEN** `cl9 daemon uninstall` runs and nothing is installed
- **THEN** it says so and exits 0
