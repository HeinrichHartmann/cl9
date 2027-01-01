# export-import Specification

## Purpose

A project leaves a machine as a snapshot and opens on another with its conversation (ADR 0031 §3).

## Requirements

### Requirement: Export leaves the node
`cl9 export [--to STORE]` SHALL stop the project's agent (refusing a busy one without `--force`), take a snapshot, record the project in the
registry as not there (the entry stays), and mark its folder in `.cl9/exported.json` with STORE/UUID and the snapshot. cl9 SHALL start
nothing in a marked folder, and `refresh` SHALL read it as not there. It SHALL refuse from inside the project's agent or isolation, a store
inside the folder, and undecided cache folders without `--force`, all before the agent is stopped. With `--delete` it SHALL remove the folder
only after the snapshot is listed, after a yes or `--yes`, and before that it SHALL print what the snapshot does not hold and is lost with the
folder (what `.resticignore` excludes, folders with a `CACHEDIR.TAG`, `.cl9/local`), also with `--yes`. It SHALL tag its snapshot `exported`,
once the snapshot is listed and after the folder is marked and the registry written; a snapshot that cannot be tagged is no export, and the
mark is removed again. The mark stays only when cl9 cannot tell whether the tag is there.

#### Scenario: Exported
- **WHEN** `cl9 -p penny export --to s3:…` succeeds
- **THEN** `cl9 list` does not show penny on this node, and the folder says where it went

#### Scenario: The snapshot fails
- **WHEN** the snapshot fails or is incomplete
- **THEN** nothing is marked, recorded or removed

#### Scenario: A file cannot be read
- **WHEN** `cl9 export --delete` meets a file it cannot read
- **THEN** the folder stays, unmarked

### Requirement: Import opens a project on a node
`cl9 import STORE/UUID [ssh://NODE] [--to DIR]` SHALL unpack the latest snapshot and place it at DIR, which it SHALL require unless the project gets a Unix user of its own (then
its home),
making the project's user where it is to have one (root commands shown and asked; `--yes` does not answer). It SHALL put the conversation where
the harness looks for the new folder, register the project, and name `cl9 agent start` as the next step; it SHALL NOT start the agent. It
SHALL refuse when the newest snapshot is not tagged `exported` (the project may still be active elsewhere) unless `--force`. It SHALL refuse
when the registry has the uuid active elsewhere, when the folder would lie inside or around a cl9 project or is not empty (naming
`cl9 import DIR` when it holds this project), and when the target's harness is older than the one that wrote the conversation.

An import SHALL claim the export: after these checks and before it places or registers the project, it removes the `exported` tag from the
snapshot, which therefore needs write access to the store. When the tag cannot be removed it SHALL fail and place nothing, also with
`--force`. An import that places nothing after the claim (the root commands declined, an error, Ctrl-C) SHALL tag the snapshot again. After the claim it
SHALL list the store again, and refuse when the claimed snapshot is not the newest, unless `--force`. When it fails after the project is
placed, it SHALL name `cl9 import DIR` to finish.

#### Scenario: A second import
- **WHEN** an export was imported and `cl9 import STORE/UUID` runs elsewhere
- **THEN** nothing is imported without `--force`

#### Scenario: A store one may only read
- **WHEN** the tag cannot be removed
- **THEN** the import fails and nothing is placed

#### Scenario: Back with its conversation
- **WHEN** penny is exported on one node, imported on another and started there
- **THEN** the agent resumes the same conversation

#### Scenario: A snapshot of a running project
- **WHEN** the newest snapshot was taken by `cl9 snapshot create`
- **THEN** nothing is imported without `--force`

### Requirement: A folder is registered where it is
`cl9 import DIR` on a folder with `cl9.toml` SHALL register it after the nesting check, and refuse when the project is at another place as
well. A folder marked as exported SHALL be opened only after a yes or `--yes`, and only while the store named in the mark has the exported
snapshot, still tagged `exported`, and none newer; else, or when the store cannot be read, it SHALL refuse unless `--force`. `--yes`
SHALL NOT skip this check. Opening it SHALL claim the export as an import does, before the project is registered; when the tag is there and
cannot be removed, it SHALL fail, also with `--force`, and the folder stays marked.

#### Scenario: Opened again, then imported
- **WHEN** an exported folder was opened again and `cl9 import STORE/UUID` runs elsewhere
- **THEN** nothing is imported without `--force`

#### Scenario: A plain clone
- **WHEN** `cl9 import .` runs in a clone of a project the registry does not know as active elsewhere
- **THEN** the clone is registered

#### Scenario: Worked on elsewhere
- **WHEN** penny was exported, imported elsewhere and snapshotted there, and `cl9 import .` runs in the old folder
- **THEN** nothing is registered without `--force`
