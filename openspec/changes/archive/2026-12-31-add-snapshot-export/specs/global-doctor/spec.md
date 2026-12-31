## MODIFIED Requirements

### Requirement: Index health checks
`cl9 global doctor` SHALL check each index entry, reading manifests and the schedule but running nothing in projects: error
when a uuid is active at two locations; warn when a folder here is missing, when it has no manifest or one that cannot be read, when
the manifest's uuid differs from the entry's, when two entries' manifests share a name, and for each entry of `cron.toml` that does
not run. It SHALL exit 1 when any error is found, 0 otherwise.

#### Scenario: Deleted folder
- **WHEN** a registered project's folder has been deleted
- **THEN** `cl9 global doctor` warns, naming `cl9 registry refresh`, and exits 0

#### Scenario: Healthy index
- **WHEN** every entry's folder has a manifest with the entry's uuid and names are unique
- **THEN** it reports no findings and exits 0

## REMOVED Requirements

### Requirement: Stale entries are removed
**Reason**: whether a project is there is an observation of the registry, not a reason to forget it (ADR 0031 §7).
**Migration**: `cl9 registry refresh` notes what is not there; `cl9 registry forget UUID` removes an entry.
