## MODIFIED Requirements

### Requirement: Isolation is declared and never weaker than declared
The manifest's `[isolation] provider` SHALL be `none`, `nono` or `unix-user`. Without `[isolation]` the node's default applies (capability
`node`), and without a default the provider is `none`. When the isolation that applies is not in place, or unknown, cl9 SHALL NOT start
the agent. A project whose folder belongs to a cl9 account SHALL NOT run without that account, whatever its manifest says.

#### Scenario: Not set up yet
- **WHEN** a project declares `unix-user` and `cl9 agent start` runs before it was set up
- **THEN** it exits 1, names `cl9 migrate isolation unix-user`, and nothing runs

#### Scenario: Agent edits the manifest
- **WHEN** the manifest of a project with a user of its own is changed to `provider = "none"`
- **THEN** `cl9 agent start` refuses
