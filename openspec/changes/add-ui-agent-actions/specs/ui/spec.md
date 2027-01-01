## MODIFIED Requirements

### Requirement: One project's UI
`cl9 ui` SHALL serve a web UI with three views over the current project: tasks (beads, Todoist or Linear), wiki
(`wiki/`) and slides (`slides/<deck>/slides.md`). It MUST be read-only: no request changes
a project, including `bd`'s own bookkeeping. The only exception is the agent's stop, start and restart in the UI that cl9d serves.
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
`cl9 info` reports it. The selector SHALL list the projects whose agent is blocked, working or idle, in that order, and the open
project also when its agent is stopped, marked as such; no other stopped one. Its first entry SHALL lead to the projects page. A project's files and tasks SHALL be read only once a client opens it.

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

#### Scenario: Stopped projects are left out
- **WHEN** one project's agent is idle, another's is stopped, and the idle one is open
- **THEN** the selector lists the link to the projects page and then only the idle one

#### Scenario: The open project is stopped
- **WHEN** the open project's agent is stopped
- **THEN** the selector still lists it, shown as `stopped`

### Requirement: The schedule in the UI
The UI for all projects SHALL show what `cl9 cron list` shows, read-only. The server MUST NOT offer any way to change
the schedule or to send a prompt.

#### Scenario: Looking at the schedule
- **WHEN** the owner opens the schedule on the phone
- **THEN** each entry has its next time and the last result per project

#### Scenario: Writing is not possible
- **WHEN** a POST, PUT, PATCH or DELETE request is made on the schedule
- **THEN** it is refused and nothing changes

## ADDED Requirements

### Requirement: A projects page
The UI for all projects SHALL have a projects page, reached from the selector's first entry, with one row per project showing the state the status
hook records, listed in this order: blocked, working, idle, stopped (no agent process, also never started). It SHALL NOT call any of them active.
The order SHALL be taken when the page is loaded or refreshed; while it is open a row MUST NOT move, and a new state SHALL only change that row.

#### Scenario: Order
- **WHEN** one agent is idle, one blocked and one project never started
- **THEN** the page lists the blocked, then the idle, then the never started one as stopped

#### Scenario: Rows stay
- **WHEN** an idle agent is stopped while the page is open
- **THEN** its row stays in place and says stopped, until the page is loaded or refreshed

### Requirement: The buttons of the projects page
Every row SHALL show start, stop and restart, in that order and in the same place, disabling what does not apply: for a stopped project only start is
enabled, for the others only stop and restart; none for a project on another machine, or when actions are not offered. From the press until the
action is done the row SHALL show a spinner and what is happening, with all three disabled; an error SHALL show on that row. A stop or
restart of a blocked or working agent SHALL be asked about first, and while it waits the row SHALL say so and offer cancel.

#### Scenario: Stopped project
- **WHEN** a project's agent is stopped
- **THEN** its row shows start enabled, and stop and restart disabled

#### Scenario: Running agent
- **WHEN** a project's agent is blocked, working or idle
- **THEN** its row shows start disabled, and stop and restart enabled

#### Scenario: Pending action
- **WHEN** stop is pressed and not yet done
- **THEN** all three buttons of the row are disabled

#### Scenario: Stop a working agent
- **WHEN** stop is pressed for a working agent and confirmed
- **THEN** the row says `stopping after this turn`, and the agent is stopped when its turn has ended

#### Scenario: Cancel
- **WHEN** cancel is pressed while a stop waits
- **THEN** the agent goes on

### Requirement: Actions need a PIN
The server SHALL offer and accept actions only when the daemon was given a PIN. Unlocking with it SHALL set an `HttpOnly`, `SameSite=Strict` cookie
derived from the PIN by HMAC; another PIN SHALL invalidate it. After five wrong tries unlocking SHALL be refused for 30 s. Reading needs no PIN.

#### Scenario: No PIN
- **WHEN** the daemon runs without a PIN
- **THEN** all buttons are disabled and every action is refused

#### Scenario: Locked
- **WHEN** an action is posted without the cookie
- **THEN** it is refused and nothing changes

#### Scenario: Guessing
- **WHEN** five wrong PINs were sent
- **THEN** also the right one is refused for 30 s

### Requirement: Other sites cannot act
An action or unlock SHALL be a POST with the header `X-CL9-Action` and an `Origin` that matches the `Host`; anything else SHALL be refused.

#### Scenario: Foreign page
- **WHEN** a POST carries another `Origin`, or no header of the page
- **THEN** it is refused
