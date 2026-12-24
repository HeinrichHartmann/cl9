## ADDED Requirements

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
Each adapter SHALL implement `running(m)` (is this project's master running), `start(m, root)` and
`send(m, text)`. `herdr` SHALL use `$CL9_HC` (default `hc`) and identify the terminal by label
`cl9.project=<uuid>`; `tmux` SHALL use one session named `cl9-<id>` on the server named by
`$CL9_TMUX` (`tmux -L`), or the default server when unset; `none` SHALL fail `start` with "no
screen manager configured".

#### Scenario: tmux adapter
- **WHEN** `CL9_TMUX` names a private server and `cl9 start` runs in an active tmux project
- **THEN** session `cl9-<id>` exists there running the fake Claude in the project root

#### Scenario: herdr command line
- **WHEN** the herdr adapter starts project 7 with uuid U
- **THEN** it runs `hc run --bg --no-parent --outlive-parent --keep --name <name> --cwd <root> --label cl9.project=U -- <launch argv>`

### Requirement: Master session id after a fresh start
`start` SHALL launch the master with `CL9_MASTER=1` in its environment. The status hook SHALL, on
`SessionStart` with `CL9_MASTER=1`, write the session id to `.cl9/sessions/master`. `info` and
`start` SHALL use that id when present, else `[master] session`. `doctor` SHALL warn when they
differ, and `doctor --fix --yes` SHALL copy it into the manifest.

#### Scenario: Fresh session recorded
- **WHEN** an active project with no `[master] session` is started and the fake Claude starts session S
- **THEN** `.cl9/sessions/master` contains S, `cl9 info --json` reports `master.session = S`, and after `doctor --fix --yes` the manifest has `session = "S"`

### Requirement: start never answers prompts
`start` MUST NOT send any input to the started session.

#### Scenario: Trust prompt
- **WHEN** the fake Claude starts with `FAKE_CLAUDE_TRUST=1`
- **THEN** `cl9 start` returns after starting it and the fake is still waiting at the prompt
