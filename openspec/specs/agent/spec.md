# agent Specification

## Purpose

The project's agent: its settings, which conversation it is, and how it is started, stopped and named (ADR 0024).

## Requirements

### Requirement: Settings are a provider and its flags
The manifest's `[agent]` SHALL hold `provider` (`claude` or `opencode`) and `args` (array of strings), passed on unchanged at every start. cl9 SHALL change neither
because of another setting. With an unknown provider nothing SHALL start.

#### Scenario: Flags
- **WHEN** `args = ["--model", "sonnet"]` and the agent is started fresh, stopped and started again
- **THEN** both command lines end with `--model sonnet`

### Requirement: The conversation is state
The id of the agent's conversation SHALL be in `.cl9/state.json` and only be written by `agent start`, `agent pin`, `agent reset`, setup and migration. No start SHALL change
`cl9.toml`.

#### Scenario: Start writes no setting
- **WHEN** an agent of an active project is started for the first time
- **THEN** `cl9.toml` is byte-identical and `state.json` has the new conversation

### Requirement: Start starts or fails
`cl9 agent start` SHALL set the project active (label `status=active`, as `cl9 activate` does) and SHALL exit 1 and start nothing when it needs a migration, or its isolation, environment or credentials are not in place. It SHALL resume the
registered conversation, or begin one with an id of its own, registered before the launch. When Claude Code has no file for the registered conversation (it never had a turn; `CLAUDE_CONFIG_DIR` respected), start and restart SHALL say so, begin a new one and register that. It SHALL succeed only after the agent has reported, and SHALL say where to look
when it does not or asks something. A running agent SHALL be left alone, with exit 0.

#### Scenario: Never had a turn
- **WHEN** the registered conversation has no file and `cl9 agent start` or `restart` runs
- **THEN** it says `session X has no conversation yet: starting a new one`, starts a new conversation and registers it

#### Scenario: Start activates
- **WHEN** `cl9 agent start` runs in a project that is not active
- **THEN** its label is `status=active` and the agent starts

#### Scenario: Agent ends at once
- **WHEN** the agent's program exits right after the launch
- **THEN** `cl9 agent start` exits 1

#### Scenario: Terminal manager fails
- **WHEN** a first start fails before anything was launched
- **THEN** no conversation is registered

### Requirement: Stop and restart
`cl9 agent stop` SHALL end the process and keep the conversation. It and `restart` SHALL refuse while the agent works or is blocked, unless `--force`. `restart --wait [SECONDS]` (default 600) SHALL instead wait while the agent works or is blocked and then restart; after the timeout it SHALL exit 1 and restart nothing. It excludes `--force`. `restart --outdated` SHALL do nothing
when the running agent has the declared flags; `cl9 list` SHALL mark one that has not.

#### Scenario: Restart
- **WHEN** an idle agent is restarted
- **THEN** a new process resumes the same conversation

#### Scenario: Restart of a busy agent
- **WHEN** `cl9 agent restart` runs while the agent is working or blocked
- **THEN** it exits 1 naming the state and the agent goes on; with `--force` it is restarted

#### Scenario: Restart after the turn
- **WHEN** `cl9 agent restart --wait` runs while the agent is working, and the turn ends
- **THEN** the agent is then restarted

#### Scenario: Still busy at the timeout
- **WHEN** `cl9 agent restart --wait 1` runs and the agent stays blocked
- **THEN** it exits 1 and the agent goes on

### Requirement: Pin and reset
`cl9 agent pin` SHALL register the conversation it was called from, and fail outside of one or while another is running as the agent. `cl9 agent reset` SHALL forget it, not while it runs.
cl9 SHALL NOT register a conversation in any other way.

#### Scenario: After /clear
- **WHEN** the owner clears the agent's conversation and runs `cl9 agent pin` in the new one
- **THEN** the next start resumes the new one

### Requirement: Another conversation is told
The hook SHALL tell a conversation that is not the registered one so, once at its start, and name `cl9 agent pin`. It SHALL write nothing for it.

#### Scenario: Not at every turn
- **WHEN** such a conversation goes on, or is compacted
- **THEN** the hook prints nothing

### Requirement: Older manifests
Migration 4 SHALL turn `[master]`, profiles and flags in `resume` into `[agent]`, and move the session to `state.json`, so that the agent's command line stays the same. What it cannot
convert it SHALL name and leave unchanged. Before the migration cl9 SHALL still read the session from `[master]`.

#### Scenario: Flags added by hand
- **WHEN** `resume = ["claude", "--resume", "S", "--model", "Sonnet"]`
- **THEN** `args = ["--model", "Sonnet"]` and the session is `S`
