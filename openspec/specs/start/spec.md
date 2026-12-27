# start Specification

## Purpose

Starting master sessions in the screen manager: `cl9 start` (active projects only), tmux and herdr adapters, and tracking the master session id after a fresh start (ADR 0005 §3, ADR 0006).

## Requirements

### Requirement: start only acts on active projects
`cl9 start` SHALL exit 0 without starting anything, printing the reason, when the project's
`status` label is not `active`, and when the running check reports the master running (printing its
terminal). Otherwise it SHALL start the agent's command line (`screen-config`) through the adapter of
`[screen] manager` and print what it started. It is a changing command under `broadcast`.

#### Scenario: Inactive project
- **WHEN** `cl9 start` runs in a project without `status=active`
- **THEN** nothing is started and it says the project is not active

#### Scenario: Master started by hand
- **WHEN** the master session runs in a pane cl9 did not create and holds `master.pid`
- **THEN** `cl9 start` starts nothing and names that pane

#### Scenario: Reboot restore
- **WHEN** `cl9 broadcast --yes start` runs over three projects, two active, none running
- **THEN** exactly the two active projects get a running master session, and a second run starts nothing

### Requirement: Screen-manager adapters
Each adapter SHALL be a `Screen` (ADR 0016): `run(command)` starts a command line in a terminal of the project, and
`send(terminal, text)` types into one. A missing, unknown or
`none` manager SHALL fail `start` with "no screen manager configured".

#### Scenario: No manager
- **WHEN** `[screen] manager = "none"` and the project is active
- **THEN** `cl9 start` fails with "no screen manager configured"

### Requirement: tmux adapter
The tmux adapter SHALL use the server named by `$CL9_TMUX` (`tmux -L`), or the default server when
unset: start = `new-session -d -s cl9-<id> -c <root> -- <argv>`; send targets the pane id
from `master.pid`, through a paste buffer named after the sending process. A pane's `TMUX_PANE` wins
over an inherited `HC_TERMINAL_ID` in the hook, so a tmux server started from a Herdr terminal needs no cleanup.

#### Scenario: tmux server started from a Herdr terminal
- **WHEN** `cl9 start` runs with `HC_TERMINAL_ID=t1` set and starts the tmux server
- **THEN** the master's `master.pid` has `terminal=tmux:<pane>`

#### Scenario: Sends to two panes at once
- **WHEN** two projects' masters are sent different texts concurrently
- **THEN** each pane receives its own text

#### Scenario: tmux start
- **WHEN** `CL9_TMUX` names a private server and `cl9 start` runs in an active tmux project
- **THEN** session `cl9-<id>` exists there running the fake Claude in the project root

### Requirement: herdr adapter
The herdr adapter SHALL use `$CL9_HC` (default `hc`): start = `hc run --bg --no-parent
--outlive-parent --keep --name cl9-<id> --cwd <root> --label cl9.project=<uuid> --label
herdr.space=<space> --label herdr.tab=<space>-master -- <argv>` (labels for display; `<space>` is
`[screen] space` if set, else a slug of the project name); send targets the terminal id from `master.pid`.

#### Scenario: herdr command line
- **WHEN** the herdr adapter starts project 7 with uuid U
- **THEN** it runs exactly `hc run --bg --no-parent --outlive-parent --keep --name cl9-7 --cwd <root> --label cl9.project=U --label herdr.space=<space> --label herdr.tab=<space>-master -- <launch argv>`

#### Scenario: herdr space label
- **WHEN** the project has `[screen] space = "work"`, or none and the name "HeinrichHartmann.com"
- **THEN** the labels are `herdr.space=work` and `herdr.tab=work-master`, or `herdr.space=heinrichhartmann-com` and `herdr.tab=heinrichhartmann-com-master`

### Requirement: Tests never reach the owner's screen manager
The e2e sandbox SHALL always set `CL9_TMUX` to the harness's private socket and `CL9_HC` to a stub
that fails loudly.

#### Scenario: herdr project in e2e
- **WHEN** an active herdr project runs `cl9 start` in the sandbox
- **THEN** it fails via the stub and no real `hc` runs

### Requirement: start never answers prompts
`start` MUST NOT send any input to the started session.

#### Scenario: Trust prompt
- **WHEN** the fake Claude starts with `FAKE_CLAUDE_TRUST=1` via the tmux adapter
- **THEN** `capture-pane` still shows the trust question and there is no `idle` status file

### Requirement: Fresh start chooses the session id
When the manifest has no `[master] session` and the harness is `claude`, `start` SHALL generate a
uuid, record it as `[master] session`, and launch `claude --session-id <uuid>` with the `args` and `wrap` of the
project's profile. When the launch fails, `start` SHALL restore the manifest. It makes no
other manifest write. Every launch, fresh or resumed, SHALL first delete a leftover `.cl9/master.pid`.

#### Scenario: Launch fails
- **WHEN** a fresh start fails in the screen manager
- **THEN** the manifest is byte-identical to before and the next `start` is again a fresh start

#### Scenario: Yolo from the first start
- **WHEN** a project with profile `claude-yolo` is started fresh, ends, and is started again
- **THEN** both command lines have `--dangerously-skip-permissions`

#### Scenario: Fresh session recorded
- **WHEN** an active project with no `[master] session` is started and the fake Claude starts
- **THEN** the manifest has the generated session, and after the fake's first event `master.pid` names it
