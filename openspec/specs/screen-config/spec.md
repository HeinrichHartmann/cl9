# screen-config Specification

## Purpose

The manifest `[screen]` table (manager, space, editor, wrap) and the one place that builds the master session command line (ADR 0005 §3); replaced ~/Projects/spaces.toml.

## Requirements

### Requirement: Screen fields in the manifest
The manifest's `[screen]` table SHALL hold `manager`, `space`, `editor` (string, a shell command
line for the editor pane; empty means no editor pane) and `wrap` (array of strings prepended to
the master's command). Missing keys SHALL read as defaults (`""`, `[]`); no migration is needed.
`init` SHALL write all four keys and accept `--editor`.

#### Scenario: Old manifest without the new keys
- **WHEN** a standard-2 manifest has `[screen]` with only `manager` and `space`
- **THEN** it loads with `editor = ""` and `wrap = []`, and `cl9 doctor` reports no error for it

#### Scenario: Wrong type
- **WHEN** `wrap` is a string instead of an array
- **THEN** `cl9 doctor` reports an error naming `screen.wrap`

### Requirement: One master launch command line
The agent's `command()` SHALL return `wrap`, then `direnv exec <root>` per the
project-environment rule (`<root>/.envrc` exists and `direnv` is on PATH), then the profile's `wrap`, the
harness (`CL9_CLAUDE` applied), `--resume <session>` unless `[master] session` is empty, and the profile's `args`. cl9 SHALL build the master's command line only there. The editor pane command SHALL
run under the same rule (`direnv exec <root> sh -c <editor>`).

#### Scenario: All parts
- **WHEN** `wrap = ["caffeinate", "-i"]`, the root has `.envrc`, direnv is on PATH, and `[master] session = "abc"`
- **THEN** the argv is `caffeinate -i direnv exec <root> <claude> --resume abc` plus the profile's `args`

#### Scenario: Nothing extra
- **WHEN** `wrap` is empty and there is no `.envrc`
- **THEN** the argv is the resume command alone

#### Scenario: No session
- **WHEN** `[master] session` is empty and `wrap` is empty
- **THEN** the argv is the harness executable alone (`claude`, or `CL9_CLAUDE`)

### Requirement: info shows the screen
`cl9 info --json` SHALL include `screen` with `manager`, `space`, `editor`, `wrap` and the
`launch` argv.

#### Scenario: JSON
- **WHEN** `cl9 info --json` runs in a project with `wrap = ["caffeinate"]`
- **THEN** `screen.launch` starts with `"caffeinate"`
