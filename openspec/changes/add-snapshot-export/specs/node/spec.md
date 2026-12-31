## ADDED Requirements

### Requirement: The node gives the default isolation
`~/.cl9/node.toml` of the operator MAY set `[isolation] default` and `[projects] root`. A project without `[isolation]` SHALL run with the
node's default; without a default it SHALL run as it says.

#### Scenario: A project that differs
- **WHEN** the node's default is `unix-user` and a project says `provider = "none"`
- **THEN** `cl9 agent start` asks once whether to start it so, `--yes` answers, and the answer is kept until either side changes
