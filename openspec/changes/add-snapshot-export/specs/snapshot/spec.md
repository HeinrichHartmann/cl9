## ADDED Requirements

### Requirement: A snapshot carries the whole project
`cl9 snapshot create` SHALL store the project's folder (minus what can be built again and `[snapshot] exclude`), its tickets' export, its
secrets, and the harness's files for its conversation and notes, with the harness's version, encrypted by restic.

#### Scenario: Restored elsewhere
- **WHEN** a snapshot is restored with `--from LOCATION/UUID --to DIR` on another machine
- **THEN** DIR has the folder, the secrets and the conversation's files, and the output names the harness's version
