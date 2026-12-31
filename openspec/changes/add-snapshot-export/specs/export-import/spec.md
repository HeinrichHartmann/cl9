## ADDED Requirements

### Requirement: Export leaves the node
`cl9 export` SHALL close the agent's sessions, take a snapshot, remove the project from the index and mark its folder as exported, naming
the store. With `--delete` it SHALL remove the folder after the snapshot was checked. It SHALL warn when the installed harness is not the latest.

#### Scenario: Exported
- **WHEN** `cl9 -p penny export --to s3:…` succeeds
- **THEN** `cl9 list` does not show penny on this node, and the folder says where it went

### Requirement: Import opens a project on a node
`cl9 import STORE/UUID` SHALL place the project by the target node's policy, register it, and resume its conversation where the harness can.
It SHALL refuse when an index knows the uuid elsewhere as not exported, when the folder would lie inside a cl9 project, and when the target's
harness is older than the one that wrote the conversation.

#### Scenario: Back with its conversation
- **WHEN** penny is exported on one node and imported on another
- **THEN** `cl9 -p penny agent start` resumes the same conversation
