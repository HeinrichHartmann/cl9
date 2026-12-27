## ADDED Requirements

### Requirement: The schedule in the UI
The UI for all projects SHALL show what `cl9 cron list` shows, read-only. The server MUST NOT offer any way to change
the schedule or to send a prompt.

#### Scenario: Looking at the schedule
- **WHEN** the owner opens the schedule on the phone
- **THEN** each entry has its next time and the last result per project

#### Scenario: Writing is not possible
- **WHEN** a POST, PUT, PATCH or DELETE request is made
- **THEN** it is refused and nothing changes
