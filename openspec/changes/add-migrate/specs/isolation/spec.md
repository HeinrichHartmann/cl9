## MODIFIED Requirements

### Requirement: Setup needs approval
`cl9 migrate isolation unix-user` SHALL print every command that needs root and run none before the user has agreed on a terminal; when cl9 was started as root it SHALL NOT ask.
`cl9 doctor --fix`, with or without `--yes`, SHALL NOT create a user or move a project; it SHALL name that command. For a project that is set up, `cl9 doctor --fix --yes` SHALL still
show and, after approval, repair what its user's home lacks and the sudo rule.

#### Scenario: Declared by hand
- **WHEN** the manifest says `unix-user`, the project was not set up, and `cl9 doctor --fix --yes` runs
- **THEN** it exits 1, names `cl9 migrate isolation unix-user`, and nothing has moved

#### Scenario: No terminal
- **WHEN** the migration runs without a terminal and not as root
- **THEN** it prints the commands, exits 1, and nothing has changed

#### Scenario: With sudo
- **WHEN** `sudo cl9 migrate isolation unix-user` runs
- **THEN** it does not ask, and the index still belongs to the user who called sudo
