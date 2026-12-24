# start Specification

## Purpose

Starting master sessions in the screen manager: `cl9 start` (active projects only), tmux and herdr adapters, and tracking the master session id after a fresh start (ADR 0005 §3, ADR 0006).

## Requirements

### Requirement: start only acts on active projects
`cl9 start` SHALL exit 0 without starting anything, printing the reason, when the project's
`status` label is not `active`, and when its master session is already running. Otherwise it SHALL
start `Manifest.launch_argv(root)` through the adapter of `[screen] manager` and print what it
started. It is a changing command under `broadcast`.

#### Scenario: Inactive project
- **WHEN** `cl9 start` runs in a project without `status=active`
- **THEN** nothing is started and it says the project is not active

#### Scenario: Reboot restore
- **WHEN** `cl9 broadcast --yes start` runs over three projects, two active, none running
- **THEN** exactly the two active projects get a running master session, and a second run starts nothing

### Requirement: Screen-manager adapters
Each adapter SHALL implement `running(m)` and `start(m, root)`. A missing, unknown or `none`
manager SHALL fail `start` with "no screen manager configured".

#### Scenario: No manager
- **WHEN** `[screen] manager = "none"` and the project is active
- **THEN** `cl9 start` fails with "no screen manager configured"

### Requirement: tmux adapter
The tmux adapter SHALL use one session `cl9-<id>` on the server named by `$CL9_TMUX` (`tmux -L`),
or the default server when unset: start = `new-session -d -s cl9-<id> -c <root> -e CL9_MASTER=1
-- <argv>`; running = `has-session -t =cl9-<id>` succeeds.

#### Scenario: tmux start
- **WHEN** `CL9_TMUX` names a private server and `cl9 start` runs in an active tmux project
- **THEN** session `cl9-<id>` exists there running the fake Claude in the project root

### Requirement: herdr adapter
The herdr adapter SHALL use `$CL9_HC` (default `hc`): start = `hc run --bg --no-parent
--outlive-parent --keep --name cl9-<id> --cwd <root> --label cl9.project=<uuid> --label herdr.space=<space> --label herdr.tab=<space>-master -- env
CL9_MASTER=1 <argv>` (Herdr only shows terminals labelled with a space and tab; `<space>` is `[screen] space`
if set, else a slug of the project name: lowercase, `[a-z0-9-]`); running = `hc ls --json --label cl9.project=<uuid>` lists at least one terminal.

#### Scenario: herdr command line
- **WHEN** the herdr adapter starts project 7 with uuid U
- **THEN** it runs exactly `hc run --bg --no-parent --outlive-parent --keep --name cl9-7 --cwd <root> --label cl9.project=U --label herdr.space=<space> --label herdr.tab=<space>-master -- env CL9_MASTER=1 <launch argv>`

#### Scenario: herdr space label
- **WHEN** the project has `[screen] space = "work"`, or none and the name "HeinrichHartmann.com"
- **THEN** the labels are `herdr.space=work` and `herdr.tab=work-master`, or `herdr.space=heinrichhartmann-com` and `herdr.tab=heinrichhartmann-com-master`

### Requirement: Tests never reach the owner's screen manager
The e2e sandbox SHALL always set `CL9_TMUX` to the harness's private socket and `CL9_HC` to a stub
that fails loudly.

#### Scenario: herdr project in e2e
- **WHEN** an active herdr project runs `cl9 start` in the sandbox
- **THEN** it fails via the stub and no real `hc` runs

### Requirement: Master session id after a fresh start
`start` SHALL delete `.cl9/sessions/master` and launch with `CL9_MASTER=1`. The status hook SHALL,
on `SessionStart` with `CL9_MASTER=1`, write the session id to `.cl9/sessions/master` only when
the file is missing. `start` SHALL always launch from the manifest; `info` SHALL prefer the pointer
over `[master] session`; `doctor` SHALL warn when they differ, and `doctor --fix --yes` SHALL set
`[master] session` (and its resume command) from the pointer.

#### Scenario: Fresh session recorded
- **WHEN** an active project with no `[master] session` is started and the fake Claude starts session S
- **THEN** `.cl9/sessions/master` contains S, `cl9 info --json` reports `master.session = S`, and after `doctor --fix --yes` the manifest has `session = "S"`

#### Scenario: Child session does not take over
- **WHEN** a second `SessionStart` with `CL9_MASTER=1` and session T arrives after S
- **THEN** `.cl9/sessions/master` still contains S

### Requirement: start never answers prompts
`start` MUST NOT send any input to the started session.

#### Scenario: Trust prompt
- **WHEN** the fake Claude starts with `FAKE_CLAUDE_TRUST=1` via the tmux adapter
- **THEN** `capture-pane` still shows the trust question and there is no `idle` status file
