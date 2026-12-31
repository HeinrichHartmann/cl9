# ui Specification

## Purpose

The read-only web UI over a project's tasks, wiki and slides (`cl9 ui`), and over all indexed projects
(`cl9 global ui`): what it shows, how it stays current, and what it must never do.

## Requirements

### Requirement: One project's UI
`cl9 ui` SHALL serve a web UI with three views over the current project: tasks (beads, Todoist or Linear), wiki
(`wiki/`) and slides (`slides/<deck>/slides.md`). It MUST be read-only: no request changes
a project, including `bd`'s own bookkeeping.
A project whose tasks provider is `none` SHALL show that it has no tasks, and no `bd` or `td` command runs.

#### Scenario: Three views
- **WHEN** `cl9 ui` runs in a project with tasks, wiki pages and a deck
- **THEN** each is shown in its own view

#### Scenario: No tasks provider
- **WHEN** the project's tasks provider is `none`
- **THEN** the tasks view says so and `bd` was not run

#### Scenario: bd fails
- **WHEN** a `bd` call fails or prints something unreadable
- **THEN** the tasks view shows the last good list, or the reason when there is none, and corrects itself once `bd` works again

#### Scenario: One bad file
- **WHEN** a wiki page or deck is unreadable or has an invalid header
- **THEN** all other pages, decks and tasks are still shown

### Requirement: One UI for all projects
`cl9 global ui` SHALL serve the same UI for every live project in the index, with a project selector.
The selector SHALL follow the index while the server runs, and SHALL show each master's state as
`cl9 info` reports it. A project's files and tasks SHALL be read only once a client opens it.

#### Scenario: Project added while running
- **WHEN** a project is registered after the server started and the selector is opened
- **THEN** the project is listed and can be opened

#### Scenario: Project moved, removed or changed
- **WHEN** an opened project's index entry gets a new path or is removed, or its tasks provider changes
- **THEN** the UI follows without a server restart

#### Scenario: Master state
- **WHEN** a project's master is idle and the selector is opened
- **THEN** the project is shown as `idle`

#### Scenario: Unopened projects cost nothing
- **WHEN** the server lists projects no client has opened
- **THEN** no `bd` command ran for them

### Requirement: Changes appear without reloading
The UI SHALL show a change to a task, wiki page or deck in the open project without a page reload.

#### Scenario: Wiki page edited
- **WHEN** a wiki page is edited while its project is open in a browser
- **THEN** the browser shows the new text without a reload

#### Scenario: Any task change
- **WHEN** a task is changed in any way (also its labels, comments or dependencies) while its project is open
- **THEN** the browser shows the change without a reload

#### Scenario: Reading causes no work
- **WHEN** a task is open in a browser and nobody writes
- **THEN** no `bd` command runs repeatedly

#### Scenario: Connection lost
- **WHEN** something changes while the browser is disconnected and it then reconnects
- **THEN** the browser shows the current content

#### Scenario: Connection dead without an error
- **WHEN** the event stream stays silent, as after the phone slept, or was refused
- **THEN** the browser replaces it and then shows the current content

### Requirement: The connection is visible
The UI SHALL show whether it is connected and since when, and when it last heard from the server, and SHALL offer a
refresh that reconnects and fetches again what is shown, the project list included. The server SHALL send an event
on a quiet stream often enough that a browser can tell a dead one.

#### Scenario: Server away
- **WHEN** the server stops while a browser has the UI open
- **THEN** the top bar says offline since when, and how old the shown state is

### Requirement: Loopback unless asked
The server SHALL bind to the loopback address unless `--host` names another one. It has no login.

#### Scenario: Default address
- **WHEN** `cl9 ui` runs without `--host`
- **THEN** it listens on 127.0.0.1 only

### Requirement: Project content cannot run code in the browser
Raw HTML in tasks, wiki pages and slides SHALL be shown as text, and links SHALL only be made for
`http`, `https`, `mailto` and relative targets. Responses SHALL carry a content security policy that
allows no inline script. Only images inside the project's `wiki/` and the opened deck's folder SHALL
be served.

#### Scenario: Script link
- **WHEN** a wiki page contains `[x](javascript:alert(1))`
- **THEN** it is shown as the plain text `x`

#### Scenario: Path outside the folder
- **WHEN** a request asks for a file outside `wiki/` or the deck's folder, by `..` or a symlink
- **THEN** the answer is 404

### Requirement: No Node at runtime
The built frontend SHALL be part of the installed package, and CI SHALL fail when the committed build
differs from what its sources give.

#### Scenario: Installed cl9
- **WHEN** cl9 is installed on a machine without Node and `cl9 ui` runs
- **THEN** the UI works

### Requirement: The schedule in the UI
The UI for all projects SHALL show what `cl9 cron list` shows, read-only. The server MUST NOT offer any way to change
the schedule or to send a prompt.

#### Scenario: Looking at the schedule
- **WHEN** the owner opens the schedule on the phone
- **THEN** each entry has its next time and the last result per project

#### Scenario: Writing is not possible
- **WHEN** a POST, PUT, PATCH or DELETE request is made
- **THEN** it is refused and nothing changes
