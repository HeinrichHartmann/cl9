# scheduled-prompts Specification

## Purpose

The owner's schedule `cron.toml`: when a prompt is due, which agents get it, how long it waits, and the audit log (ADR 0018).

## Requirements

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
`to` SHALL be `key=value` (the labels `broadcast -l` uses), whole uuids separated by commas, or `all`; a name or a number
is a mistake of that entry, and the others still run. It SHALL be resolved each time the entry is due. cl9d's records name
projects by uuid; cl9d SHALL refuse to start, and to run a round, on records with numbers (`global-doctor`).

#### Scenario: Label
- **WHEN** an entry has `to = "routine=daily"` and two of three projects have that label
- **THEN** exactly those two get the prompt

#### Scenario: Label added later
- **WHEN** a project gets the label after the entry was written
- **THEN** it gets the prompt the next time

#### Scenario: Nobody
- **WHEN** no project matches
- **THEN** nothing is sent and `cl9 cron list` says so

#### Scenario: Unknown uuid
- **WHEN** an entry's `to` has the uuid of a project and one that no project has
- **THEN** the project gets the prompt, and `cl9 cron list` names the unknown one

#### Scenario: A name or a number
- **WHEN** an entry has `to = "math"` or `to = "1,4"`
- **THEN** it does not run, `cl9 cron list` says why, and the other entries run

### Requirement: Due once
Each time of an entry SHALL be handled once, also across restarts. An entry that is new, or whose `cron` changed,
SHALL NOT become due for times before it was first read. Of several times since the last round only the latest
SHALL count, and only when it is later than the last one handled, so a clock that is set back repeats nothing.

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
- **WHEN** the latest time is more than 3 hours ago
- **THEN** nothing is sent and the result is `outdated`

#### Scenario: Clock change
- **WHEN** an entry is due daily at 2:30 on the days the clocks change
- **THEN** it is due exactly once on each of them

### Requirement: An unreadable state file
A state file whose content is wrong SHALL be set aside and treated as new, with a line in the log. When it cannot be read for
another reason, the round SHALL fail and the file SHALL stay.

#### Scenario: Too many open files
- **WHEN** reading the state file fails once with an error of the system
- **THEN** the file stays as it is, and the next round goes on with it

### Requirement: Delivery to a ready agent
A due prompt SHALL be delivered as `cl9 send` does, with the message id `<entry>-<yyyymmdd-hhmm>` (the UTC time it
was due), the same for all its projects. An agent is ready when the one check for a running master (`session-status`) says so:
its hook has reported for this session, and the recorded process still runs. A ready agent SHALL get the prompt in state
`started`, `idle` or `working`. The daemon SHALL start no agent, and SHALL send a project at most one prompt per round.

#### Scenario: Idle
- **WHEN** an entry is due and the agent is idle
- **THEN** the text and the reply clause arrive in its terminal, and `cl9 msg show <id>` shows it as sent

#### Scenario: Working
- **WHEN** an entry is due and the agent is working
- **THEN** the prompt is sent in the same round

#### Scenario: Two entries at the same time
- **WHEN** two entries for one ready project are due at the same time
- **THEN** they are sent in different rounds

#### Scenario: Killed while sending
- **WHEN** the daemon dies after recording a prompt and before recording its outcome
- **THEN** after the restart the result is `uncertain` and it is not sent again

### Requirement: A prompt waits up to 3 hours
While the agent is `blocked`, not ready, or cannot be reached, a due prompt SHALL wait and be tried each round, at most one per
entry and project, a newer one replacing it. More than 3 hours after its time it SHALL be dropped as `outdated`.

#### Scenario: Spawned, then ready
- **WHEN** the agent's process runs but its hook has not reported yet, and reports a minute later
- **THEN** the prompt waits, and is sent once after the report

#### Scenario: Record of an earlier process
- **WHEN** `master.pid` names a pid that now belongs to another process
- **THEN** the prompt waits

#### Scenario: A question is open
- **WHEN** the agent is `blocked` when the entry is due and idle ten minutes later
- **THEN** nothing is typed while it is blocked, and the prompt arrives once afterwards

#### Scenario: Started later
- **WHEN** an entry is due at 7:30, the agent does not run, and it is started at 8:00
- **THEN** it gets the prompt once, and other projects got theirs at 7:30

#### Scenario: Outdated
- **WHEN** the agent cannot take the prompt within 3 hours
- **THEN** the prompt is dropped, no message file is left, and the result is `outdated`

### Requirement: A waiting prompt follows the schedule
Before sending, the entry's present `to` SHALL still select the project, else the prompt is dropped; the present `text` is sent. A
removed entry or a changed `cron` SHALL drop its waiting prompts. While the schedule or the project's manifest cannot be read, waiting prompts SHALL be kept and not sent.

#### Scenario: Corrected in time
- **WHEN** a prompt waits for a project whose agent does not run and the owner changes `to` so that it no longer selects that project
- **THEN** the project does not get it

### Requirement: One project cannot stop the others
Every command run in a round SHALL have a timeout. A timeout or an unexpected error after the prompt was recorded as being sent
SHALL be `uncertain` and is not tried again. When the screen manager refuses, nothing has arrived: the prompt waits on. An
unexpected error before that SHALL be `failed`. An error in one project SHALL NOT keep others
from their prompts.

#### Scenario: Hanging screen manager
- **WHEN** the send command for one project never returns
- **THEN** its result is `uncertain`, the next project gets its prompt, and later rounds run

#### Scenario: Broken project
- **WHEN** looking at one project raises an unexpected error
- **THEN** the other projects get their prompts in the same round

### Requirement: cron list tells what happens
`cl9 cron list [--json]` SHALL show each entry's `cron`, `to`, the projects it selects now, the next time, and per
project the last result (`sent`, `waiting` and for what, `outdated`, `uncertain`, `failed`) with its time and
message id, and SHALL say when no daemon runs, when it has not finished a round yet, or when the last one is more than two minutes ago. It changes nothing.

#### Scenario: No daemon
- **WHEN** entries exist and no daemon runs
- **THEN** the entries are listed with a warning that nothing will be sent

### Requirement: Audit log
Every event of a scheduled prompt SHALL be one JSON line in `audit.jsonl` in the cache folder (`global-state`), with its time, the
event, entry, project and message id, and a detail where there is one: `due`, `waiting` (when its reason is new or changes, not
each round), `sent`, `outdated`, `dropped`, `uncertain`, `failed`. None SHALL be sampled or left out. The prompt's text SHALL NOT
be in it.

#### Scenario: A prompt's history
- **WHEN** a prompt waits for an agent that does not run and is sent an hour later
- **THEN** the log has `due`, one `waiting` with the reason, and `sent`, all with the same message id

### Requirement: The audit log is bounded
The audit log SHALL keep at most the latest 10,000 events and none older than 30 days, and a detail SHALL be cut at 500
characters. When it cannot be written, the daemon's log SHALL say so and the prompts SHALL go on.

#### Scenario: Too many events
- **WHEN** the log has 10,000 events and another one happens
- **THEN** the oldest is gone and the new one is there

#### Scenario: Old events
- **WHEN** the log has events from 31 days ago and the daemon runs, also when no prompt is due
- **THEN** they are removed

#### Scenario: Log not writable
- **WHEN** the audit log cannot be written and an entry is due
- **THEN** the prompt is sent, and the daemon's log says what is wrong
