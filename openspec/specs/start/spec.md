# start Specification

## Purpose

The terminal managers the agent is started in: tmux and herdr. What starting means: `agent` (ADR 0024).

## Requirements

### Requirement: Screen-manager adapters
Each adapter SHALL be a `Screen` (ADR 0016): `run(command)` starts a command line in a terminal of the project, and
`send(terminal, text)` types into one. A missing, unknown or
`none` manager SHALL fail `start` with "no screen manager configured".

#### Scenario: No manager
- **WHEN** `[screen] manager = "none"` and the project is active
- **THEN** `cl9 agent start` fails with "no screen manager configured"

### Requirement: tmux adapter
The tmux adapter SHALL use the server named by `$CL9_TMUX` (`tmux -L`), or the default server when
unset: start = `new-session -d -s <name>-<uuid4> -c <root> -- <argv>`; send targets the pane id
from `master.pid`, through a paste buffer named after the sending process. A pane's `TMUX_PANE` wins
over an inherited `HC_TERMINAL_ID` in the hook, so a tmux server started from a Herdr terminal needs no cleanup.

#### Scenario: tmux server started from a Herdr terminal
- **WHEN** `cl9 agent start` runs with `HC_TERMINAL_ID=t1` set and starts the tmux server
- **THEN** the master's `master.pid` has `terminal=tmux:<pane>`

#### Scenario: Sends to two panes at once
- **WHEN** two projects' masters are sent different texts concurrently
- **THEN** each pane receives its own text

#### Scenario: tmux start
- **WHEN** `CL9_TMUX` names a private server and `cl9 agent start` runs in an active tmux project
- **THEN** session `<name>-<uuid4>` exists there running the fake Claude in the project root

### Requirement: Terminal names
A terminal SHALL be named `<name>-<first 4 characters of the uuid>`: the project's name in lower case, characters other than
`a-z`, `0-9`, `-` and `_` as `-`, shortened so that the whole has at most 32 characters. Before a launch cl9 SHALL look for a
terminal that is open for the project (tmux: started in its folder; Herdr: labelled with its uuid) under such a name, one with
an earlier name of the project or `cl9-<number>`, and then not launch. A running agent is found by `master.pid`, not by name.

#### Scenario: A terminal with an old name is open
- **WHEN** a terminal `cl9-7` is open for the project, no agent is recorded, and `cl9 agent start` runs
- **THEN** it fails, naming that terminal

### Requirement: herdr adapter
The herdr adapter SHALL use `$CL9_HC` (default `hc`): start = `hc run --bg --no-parent
--outlive-parent --keep --name <name>-<uuid4> --cwd <root> --label cl9.project=<uuid> --label
herdr.space=<space> --label herdr.tab=<space>-master -- <argv>` (labels for display; `<space>` is
`[screen] space` if set, else a slug of the project name); send targets the terminal id from `master.pid`.

#### Scenario: herdr command line
- **WHEN** the herdr adapter starts project `Math` with uuid U, which begins `b0a1`
- **THEN** it runs exactly `hc run --bg --no-parent --outlive-parent --keep --name math-b0a1 --cwd <root> --label cl9.project=U --label herdr.space=<space> --label herdr.tab=<space>-master -- <launch argv>`

#### Scenario: herdr space label
- **WHEN** the project has `[screen] space = "work"`, or none and the name "HeinrichHartmann.com"
- **THEN** the labels are `herdr.space=work` and `herdr.tab=work-master`, or `herdr.space=heinrichhartmann-com` and `herdr.tab=heinrichhartmann-com-master`

### Requirement: Tests never reach the owner's screen manager
The e2e sandbox SHALL always set `CL9_TMUX` to the harness's private socket and `CL9_HC` to a stub
that fails loudly.

#### Scenario: herdr project in e2e
- **WHEN** an active herdr project runs `cl9 agent start` in the sandbox
- **THEN** it fails via the stub and no real `hc` runs

### Requirement: start never answers prompts
`start` MUST NOT send any input to the started session.

#### Scenario: Trust prompt
- **WHEN** the fake Claude starts with `FAKE_CLAUDE_TRUST=1` via the tmux adapter
- **THEN** `capture-pane` still shows the trust question and there is no `idle` status file
