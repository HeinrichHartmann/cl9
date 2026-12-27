## ADDED Requirements

### Requirement: The schedule is one file of the owner
The schedule SHALL be `$CL9_HOME/cron.toml`: one table per entry, its name matching `[A-Za-z0-9._-]+`, with
exactly `cron` (five fields, local time), `to` and `text`. cl9 SHALL never write it, SHALL read no schedule from a
project, and SHALL follow changes within a minute without a restart. A missing file is an empty schedule.

#### Scenario: One entry is wrong
- **WHEN** one entry has an invalid `cron`, `to`, name or key and another is right
- **THEN** the right one runs, and `cl9 cron list` names the wrong one and what is wrong

#### Scenario: The file cannot be parsed
- **WHEN** the file is not valid TOML
- **THEN** nothing new becomes due, the UI keeps running, and `cl9 cron list` fails with the reason

### Requirement: An entry selects projects when it is due
`to` SHALL be `key=value` (the labels `broadcast -l` uses), a list of project ids, or `all`. It SHALL be resolved
each time the entry is due.

#### Scenario: Label
- **WHEN** an entry has `to = "routine=daily"` and two of three projects have that label
- **THEN** exactly those two get the prompt

#### Scenario: Label added later
- **WHEN** a project gets the label after the entry was written
- **THEN** it gets the prompt the next time

#### Scenario: Nobody
- **WHEN** no project matches, or an id is unknown
- **THEN** nothing is sent for it and `cl9 cron list` says so

### Requirement: Due once
Each time of an entry SHALL be handled once, also across restarts. An entry that is new, or whose `cron` changed,
SHALL NOT become due for times before it was first read. Of several times since the last round only the latest
SHALL count.

#### Scenario: Restart
- **WHEN** the daemon is restarted a minute after a prompt was sent
- **THEN** it is not sent again

#### Scenario: Asleep
- **WHEN** the Mac slept from 7:00 to 9:00 and the entry is due at 7:30
- **THEN** the prompt is sent once at 9:00

#### Scenario: Asleep over the weekend
- **WHEN** an entry is due daily at 7:30 and the Mac slept from Friday to Monday 8:00
- **THEN** one prompt is sent, for Monday

#### Scenario: Too late
- **WHEN** the latest time is more than 4 hours ago
- **THEN** nothing is sent and the result is `missed`

#### Scenario: Clock change
- **WHEN** an entry is due daily at 2:30 on the days the clocks change
- **THEN** it is due exactly once on each of them

### Requirement: Delivery waits for the agent
A due prompt SHALL be delivered as `cl9 send` does, with the message id `<entry>-<yyyymmdd-hhmm>` (the UTC time it
was due), the same for all its projects. While the agent is `working` or `blocked` it SHALL wait, at most one per
entry and project, a newer one replacing it, and at most 4 hours. When the agent does not run it SHALL be skipped.
The daemon SHALL start no agent, and SHALL send a project at most one prompt per round.

#### Scenario: Idle
- **WHEN** an entry is due and the agent is idle
- **THEN** the text and the reply clause arrive in its terminal, and `cl9 msg show <id>` shows it as sent

#### Scenario: Busy, then idle
- **WHEN** the agent is working when the entry is due and idle ten minutes later
- **THEN** the prompt arrives once, after it has become idle

#### Scenario: Busy for hours
- **WHEN** the agent is not idle within 4 hours
- **THEN** the prompt is dropped and the result is `missed`

#### Scenario: Not running
- **WHEN** the agent does not run
- **THEN** no message file is written, the result is `not running`, and other projects still get theirs

#### Scenario: Two entries at the same time
- **WHEN** two entries for one idle project are due at the same time
- **THEN** they are sent in different rounds, the second when the agent is idle again

#### Scenario: Killed while sending
- **WHEN** the daemon dies after recording a prompt and before recording its outcome
- **THEN** after the restart the result is `uncertain` and it is not sent again

### Requirement: cron list tells what happens
`cl9 cron list [--json]` SHALL show each entry's `cron`, `to`, the projects it selects now, the next time, and per
project the last result (`sent`, `waiting`, `missed`, `not running`, `uncertain`, `failed`) with its time and
message id, and SHALL say when no daemon runs. It changes nothing.

#### Scenario: No daemon
- **WHEN** entries exist and no daemon runs
- **THEN** the entries are listed with a warning that nothing will be sent
