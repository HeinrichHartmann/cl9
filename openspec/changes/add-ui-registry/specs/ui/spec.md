## MODIFIED Requirements

### Requirement: One UI for all projects
`cl9 global ui` SHALL serve the same UI for every project of the registry, here and on other machines, with a project selector that says the machine. The selector SHALL follow the
registry while the server runs, and SHALL show each agent's state. A project's files and tasks SHALL be read only once a client opens it. The UI that cl9d serves SHALL show the
same projects.

#### Scenario: Project on another machine
- **WHEN** a project on another machine is opened
- **THEN** its tasks with comments, its wiki and its slides with images are shown as for a local one

#### Scenario: Changed there
- **WHEN** a wiki page or a task is changed on the other machine while the project is open
- **THEN** the browser shows it without a reload

#### Scenario: Machine not reached
- **WHEN** a machine does not answer
- **THEN** the selector opens as fast as usual, its projects are shown as not reached with the time they were last seen, and all others work

#### Scenario: Connection lost
- **WHEN** the connection breaks while a project is open
- **THEN** the last content stays, marked as not up to date, and is current again once the machine is back

#### Scenario: Nobody looks
- **WHEN** the last browser has left some minutes ago
- **THEN** nothing of cl9 runs on the other machine any more

#### Scenario: Unopened projects cost nothing
- **WHEN** the server lists projects no client has opened
- **THEN** no `bd` command ran for them

#### Scenario: Project added while running
- **WHEN** a project is imported or registered after the server started and the selector is opened
- **THEN** the project is listed and can be opened

#### Scenario: Project moved, removed or changed
- **WHEN** an opened project's entry gets a new location or is removed, or its tasks provider changes
- **THEN** the UI follows without a server restart

#### Scenario: Master state
- **WHEN** a project's agent is idle and the selector is opened
- **THEN** the project is shown as `idle`

## ADDED Requirements

### Requirement: Nothing runs through the UI
A request SHALL NOT be able to change a project or to choose what runs on any machine. The machine, the path and the uuid of a command SHALL come from the registry here; everything else
from the browser SHALL be passed as data, never on a command line.

#### Scenario: Unknown project
- **WHEN** a request names a uuid that is not in the registry
- **THEN** the answer is 404 and no `ssh` started

#### Scenario: Hostile task id or file name
- **WHEN** a request for a project elsewhere has shell characters, options or `..` in a task id, deck or file name
- **THEN** the answer is an error, the text is on no command line, and no file outside `wiki/` and the deck's folder is served
