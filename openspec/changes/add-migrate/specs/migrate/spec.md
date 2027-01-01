## ADDED Requirements

### Requirement: One command for changes that carry data
`cl9 migrate WHAT TARGET` SHALL carry out the migrations cl9 knows, and refuse others with a list of those. `doctor` SHALL NOT carry out any of them, with no option; when the
manifest asks for an isolation that is not set up, it SHALL name the command.

#### Scenario: Unknown pair
- **WHEN** `cl9 migrate tasks linear` runs
- **THEN** it exits 1, lists the known migrations, and nothing has changed

### Requirement: Nothing without a yes
It SHALL print what comes along, what does not, and every command that needs root, and SHALL change nothing before the owner agreed on a terminal. When cl9 was started as root it
SHALL NOT ask.

#### Scenario: No terminal
- **WHEN** it runs without a terminal and not as root
- **THEN** it prints the plan, exits 1, and nothing has changed

### Requirement: The agent hands over
When the agent runs and a new conversation will begin, it SHALL be asked to write `.cl9/handover.md`, and be stopped only after it replied. A busy or blocked agent SHALL NOT be
interrupted without `--force`; `--no-handover` SHALL skip the request. The generated brief SHALL tell agents to read that file first. The migration SHALL NOT run from inside the
project's own agent.

#### Scenario: No answer
- **WHEN** the agent does not reply in time
- **THEN** the migration ends with exit 1, the agent still runs, and nothing has moved

### Requirement: An interrupted migration can go on
While a migration is unfinished, the agent SHALL NOT start, `doctor` SHALL report it, and another migration SHALL be refused. The same command SHALL go on where it was and make
nothing twice. The source SHALL stay, except for a rename on the same disk.

#### Scenario: Interrupted between two tickets
- **WHEN** moving tickets stops after 3 of 5 and the command runs again
- **THEN** there are 5 issues, and the manifest names the new provider

### Requirement: Isolation
`cl9 migrate isolation unix-user` SHALL set up the project's user as the isolation specification says. `cl9 migrate isolation none --to PATH` SHALL move the project back to the
operator, into PATH, and keep the user's account.

#### Scenario: There and back
- **WHEN** a project gets a user of its own and goes back
- **THEN** its files belong to the operator at PATH, the index names PATH, and the uuid is the same

### Requirement: Tasks to GitHub
`cl9 migrate tasks github` SHALL create an issue for every task, closed ones too, with title, text, comments, labels, priority, state and dependencies. It SHALL verify them before
it changes the manifest, and leave the old store. What cannot be represented SHALL be in the plan. For a public repository it SHALL say how many tickets become public and refuse
without `--public`.

#### Scenario: Public repository
- **WHEN** the repository is public and `--public` is missing
- **THEN** no issue is created

### Requirement: Failures that pass are retried
A call to a task provider that fails with a rate limit, a server error or a network error SHALL be repeated with growing, jittered waits, never shorter than a `Retry-After`
GitHub sends; any other error SHALL NOT be. A request that creates something and may have been carried out SHALL NOT be sent again before `cl9 migrate tasks` has looked for
what is there, also in GitHub's REST list, which has a new issue sooner than its GraphQL list. This no-duplicates guarantee is that of `cl9 migrate tasks` only: a plain
`cl9 task create` whose answer is lost reports the error and does not send it again, and running it once more may make a second task. Each wait SHALL be said on stderr with how far the migration got. `cl9 migrate tasks` SHALL give up when the next wait would end later than `--retry-for`
(default 30 minutes), say how many tickets are there, and go on from there when run again. Commands that do not carry data SHALL give up after seconds.

#### Scenario: Rate limit with a time
- **WHEN** GitHub refuses an issue with `Retry-After: 64`
- **THEN** stderr says it retries in about 64 s, and the migration completes

#### Scenario: Lost answer
- **WHEN** GitHub creates an issue, the answer is lost, and the GraphQL list does not have it yet
- **THEN** the migration finds it and creates no second one

#### Scenario: Time is over
- **WHEN** GitHub keeps refusing beyond `--retry-for`
- **THEN** it exits 1, names the count reached, and the same command goes on

### Requirement: In migration is a status
From the owner's yes until all is done, `cl9 migrate` SHALL keep the status "in migration" in `.cl9/migration.json` with what, target, since when and how to resume: written
first, before the handover, before the agent is stopped and before anything is copied, and removed last. While the status is there every command about the project SHALL warn in one line on stderr, without changing its
exit code or what it prints as `--json`; the lists SHALL show it as the project's state; and the agent SHALL NOT start.

#### Scenario: The mark comes first
- **WHEN** the owner agreed and the process is killed while the agent writes the handover
- **THEN** the mark is there, and the same command goes on

#### Scenario: No handover
- **WHEN** the agent does not reply
- **THEN** nothing has changed, and the mark is removed again

#### Scenario: Warning
- **WHEN** a command about a project in migration runs
- **THEN** stderr says since when and which command goes on with it, and the command does what it does otherwise

#### Scenario: Cleaned up
- **WHEN** the migration is done
- **THEN** no folder is marked as in migration, and nothing warns
