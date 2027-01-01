# node Specification

## Purpose

The node's settings, `node.toml`: the default isolation, and the question when a project differs (ADR 0031 §1, §2).

## Requirements

### Requirement: The node gives the default isolation
`~/.cl9/node.toml` of the operator MAY set `[isolation] default` and `[snapshot] location`, the store of
projects that name none; one with `[snapshot] provider = "none"` SHALL take no snapshots. A project without `[isolation]` SHALL run with the
node's default; without a default it SHALL run as it says. A `node.toml` that cannot be read as meant SHALL be an error, and start nothing,
only for a project that relies on the default; for a project with `[isolation]` it SHALL be a warning. Inside nono the provider of a project
without `[isolation]` SHALL be nono, and a file the isolation refuses to open SHALL count as no file. cl9 has no projects folder: a
`[projects]` table SHALL be such an error, naming `[projects] root`.

#### Scenario: A project that differs
- **WHEN** the node's default is `unix-user` and a project says `provider = "none"`
- **THEN** `cl9 agent start` asks once whether to start it so, `--yes` answers, and the answer is kept until either side changes
