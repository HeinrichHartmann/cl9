## ADDED Requirements

### Requirement: Export leaves the node
`cl9 export [--to STORE]` SHALL stop the project's agent (refusing a busy one without `--force`), take a snapshot, record the project in the
registry as not there (the entry stays), and mark its folder in `.cl9/exported.json` with STORE/UUID and the snapshot. cl9 SHALL start
nothing in a marked folder, and `refresh` SHALL read it as not there. It SHALL refuse from inside the project's agent or isolation, a store
inside the folder, and undecided cache folders without `--force`, all before the agent is stopped. With `--delete` it SHALL remove the folder
only after the snapshot is listed, after a yes or `--yes`.

#### Scenario: Exported
- **WHEN** `cl9 -p penny export --to s3:…` succeeds
- **THEN** `cl9 list` does not show penny on this node, and the folder says where it went

#### Scenario: The snapshot fails
- **WHEN** the snapshot fails or is incomplete
- **THEN** nothing is marked, recorded or removed

### Requirement: Import opens a project on a node
`cl9 import STORE/UUID [ssh://NODE] [--to DIR]` SHALL unpack the latest snapshot and place it at DIR, else `projects.root`/NAME of the node,
making the project's user where it is to have one (root commands shown and asked; `--yes` does not answer). It SHALL put the conversation where
the harness looks for the new folder, register the project, and start the agent, which resumes it (the isolation question is asked, or `--yes`
answers; a start that fails leaves the import done). It SHALL refuse when the registry has the uuid active elsewhere, when the folder would lie
inside or around a cl9 project or is not empty, and when the target's harness is older than the one that wrote the conversation.

#### Scenario: Back with its conversation
- **WHEN** penny is exported on one node and imported on another
- **THEN** the agent resumes the same conversation

### Requirement: A folder is registered where it is
`cl9 import DIR` on a folder with `cl9.toml` SHALL register it after the nesting check, and refuse when the project is at another place as
well. A folder marked as exported SHALL be opened only after a yes or `--yes`.

#### Scenario: A plain clone
- **WHEN** `cl9 import .` runs in a clone of a project the registry does not know as active elsewhere
- **THEN** the clone is registered
