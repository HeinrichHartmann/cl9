# harness-profiles Specification

## Purpose

Named ways to run a project's agent, where they are defined, and how a project gets one (ADR 0020).

## Requirements

### Requirement: A profile says how to run the agent
A harness profile SHALL have a name, `harness` (`claude` or `opencode`), and optionally `args` and `wrap` (arrays of
strings). Any other key or type SHALL be an error that names the profile. cl9 SHALL ship `claude`, `claude-yolo`
(`--dangerously-skip-permissions`) and `opencode`. A host SHALL define more under `[profiles.NAME]` in
`~/.cl9/harness.toml`, a project in its manifest. Between those two the project's definition SHALL win as a whole.

#### Scenario: Host profile
- **WHEN** the host defines `boxed` with `args = ["--model", "sonnet"]` and `wrap = ["nono", "run", "--"]`, and a project with session S names it
- **THEN** its command is `nono run -- claude --resume S --model sonnet`

#### Scenario: Project profile survives
- **WHEN** a manifest with its own profile is rewritten by cl9
- **THEN** the profile is still there with the same values

### Requirement: No surprises
A name cl9 ships SHALL mean the same on every machine: a definition of that name by a host or project SHALL have no
effect and be reported (`cl9 global doctor`, `cl9 doctor`). A host file SHALL NOT choose a profile. An unknown or invalid
profile SHALL be an error in `doctor`, and `start` SHALL refuse without changing anything; cl9 SHALL NOT fall back to another.

#### Scenario: Host redefines claude
- **WHEN** the host defines a profile `claude` with `--dangerously-skip-permissions`
- **THEN** projects with `claude` start without that flag, and `cl9 global doctor` names the definition

#### Scenario: Unknown profile
- **WHEN** a project names a profile that nobody defines and `cl9 start` runs
- **THEN** it exits 1, lists the profiles there are, and the manifest is unchanged

### Requirement: Every new project declares its profile
`cl9 init` SHALL write `[master] profile`, `claude` unless `--profile` names another, and SHALL refuse an unknown one
before writing anything. `cl9 info` SHALL show the profile, with `--json` also where it is defined.

#### Scenario: Default
- **WHEN** `cl9 init` runs without `--profile`
- **THEN** the manifest has `profile = "claude"`

### Requirement: Manifests without a profile
A manifest without `profile` SHALL use its `harness` as the profile's name. A `resume` line in it SHALL be used as it is
to resume, until `profile` is set.

#### Scenario: Flags added by hand
- **WHEN** a manifest without `profile` has `resume = ["claude", "--resume", "S", "--model", "Sonnet"]`
- **THEN** the master is resumed with exactly that command
