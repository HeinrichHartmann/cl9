## MODIFIED Requirements

### Requirement: Stop and restart
`cl9 agent stop` SHALL end the process and keep the conversation. It and `restart` SHALL refuse while the agent works or is blocked, unless `--force`.
`restart --outdated` SHALL do nothing when the running agent has the declared flags; `cl9 list` SHALL mark one that has not.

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

## ADDED Requirements

### Requirement: Waiting for the turn
`stop --wait [SECONDS]` and `restart --wait [SECONDS]` (default 600) SHALL wait while the agent works or is blocked and then stop or restart; after
the timeout they SHALL exit 1 and change nothing. `--wait` excludes `--force`.

#### Scenario: Stop after the turn
- **WHEN** `cl9 agent stop --wait` runs while the agent is working, and the turn ends
- **THEN** the agent is then stopped

### Requirement: The terminal goes with the agent
Stop SHALL close the agent's terminal: in Herdr it is also removed, so that its tab, and the space, close when nothing else is in them; in tmux its
pane. Other tabs and windows SHALL be left alone.

#### Scenario: The owner's window
- **WHEN** the owner has another window in the agent's tmux session and the agent is stopped
- **THEN** that window stays
