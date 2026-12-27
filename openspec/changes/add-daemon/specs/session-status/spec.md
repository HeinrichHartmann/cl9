## MODIFIED Requirements

### Requirement: init and doctor install and register the hook
`init` and `doctor --fix` SHALL install `.cl9/hooks/status.sh` (identical to the packaged copy; run
through `sh`, so no executable bit is needed), ensure `.claude/settings.local.json` is listed in
`.gitignore`, and add cl9's entry for each of its seven events to `.claude/settings.local.json`,
creating it if missing and keeping every other entry. `doctor` SHALL warn when the script is missing or
differs, an entry is missing or points elsewhere, or the gitignore line is missing.

#### Scenario: Existing settings kept
- **WHEN** `settings.local.json` already has a permission rule and another hook
- **THEN** after `doctor --fix` both are still there next to cl9's entries

#### Scenario: Moved project
- **WHEN** a project with registered hooks is moved and `doctor --fix` runs
- **THEN** each event has exactly one cl9 entry, pointing at the new root

#### Scenario: Outdated script
- **WHEN** `.cl9/hooks/status.sh` differs from the packaged copy
- **THEN** `doctor` warns and `doctor --fix` replaces it

## ADDED Requirements

### Requirement: A turn that breaks off ends
`Stop`, `StopFailure` (an API error) and `Interrupt` SHALL each record `idle`. A `SessionStart` with source `compact` SHALL
change nothing, since it happens in the middle of a turn as well as between turns.

#### Scenario: Interrupted
- **WHEN** the owner interrupts the master's turn
- **THEN** `master.pid` says `state=idle`

#### Scenario: Rate limit
- **WHEN** a turn ends with an API error
- **THEN** `master.pid` says `state=idle`

#### Scenario: Compaction while working
- **WHEN** the master compacts its conversation during a turn
- **THEN** `master.pid` still says `state=working`
