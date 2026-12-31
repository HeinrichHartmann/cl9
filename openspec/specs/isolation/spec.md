# isolation Specification

## Purpose

What keeps a project's processes away from the rest of the machine: nono or a Unix user of its own, how it is set up, and what the owner agrees to (ADR 0021).

## Requirements

### Requirement: Isolation is declared and never weaker than declared
The manifest's `[isolation] provider` SHALL be `none`, `nono` or `unix-user`. Without `[isolation]` the node's default applies (capability
`node`), and without a default the provider is `none`. When the isolation that applies is not in place, or unknown, cl9 SHALL NOT start
the agent. A project whose folder belongs to a cl9 account SHALL NOT run without that account, whatever its manifest says.

#### Scenario: Not set up yet
- **WHEN** a project declares `unix-user` and `cl9 agent start` runs before it was set up
- **THEN** it exits 1, names `cl9 migrate isolation unix-user`, and nothing runs

#### Scenario: Agent edits the manifest
- **WHEN** the manifest of a project with a user of its own is changed to `provider = "none"`
- **THEN** `cl9 agent start` refuses

### Requirement: Setup needs approval
`cl9 doctor --fix --yes` SHALL print every command that needs root and run none before the user has agreed on a terminal; when
cl9 was started as root it SHALL NOT ask. `--fix` without `--yes` SHALL run none.

#### Scenario: No terminal
- **WHEN** it runs without a terminal and not as root
- **THEN** it prints the commands, exits 1, and nothing has changed

#### Scenario: With sudo
- **WHEN** `sudo cl9 doctor --fix --yes` runs
- **THEN** it does not ask, and the index still belongs to the user who called sudo

### Requirement: A Unix user per project
The setup SHALL create the user `cl9-<name>`, or `cl9-<name>-<first 4 characters of the uuid>` when that name is taken, with the
project's uuid in its comment. cl9 SHALL find the user by that uuid, never by the project's name. The setup SHALL move the project to
`/home/<user>/<folder>`, give it to that user, keep it open to the operator and closed to others, and update the index. It
SHALL refuse an account or a folder that is not this project's, a running agent, and folders that cannot be moved safely.

#### Scenario: Two projects
- **WHEN** two projects are set up
- **THEN** neither user can read the other's project, and the operator can read and write both

#### Scenario: The same name
- **WHEN** two projects with the same name are set up
- **THEN** each gets a user of its own

#### Scenario: Another name
- **WHEN** the name of a project that was set up changes in its manifest
- **THEN** it goes on with the same user in the same place, and there is nothing to approve

#### Scenario: Again
- **WHEN** it runs a second time
- **THEN** there is nothing to approve

### Requirement: Project code runs as the project's user
The agent, `cl9 run` and every program cl9 starts in the project's folder SHALL run as the project's user, without the operator's
variables. `cl9 agent start`, `info` and `send` by the operator SHALL work as without isolation.

#### Scenario: Agent
- **WHEN** the operator runs `cl9 agent start` and `cl9 send` in an isolated project
- **THEN** the agent's process belongs to the project's user, its state is recognised, and the text arrives

### Requirement: The operator may act as the project users
The operator SHALL be the account that runs cl9, or the one that called sudo; cl9 SHALL NOT ask for a name. When sudo wants a
password from it to act as a project user, setup SHALL offer, among the commands to approve, a sudo rule limited to the group
`cl9-agents`, checked before it takes effect. A password typed shortly before SHALL NOT count as permission.

#### Scenario: Rule needed
- **WHEN** an operator without such a right sets up a project and approves
- **THEN** it can act as that project's user without a password, still not as root or another person, and the next project offers no rule

#### Scenario: Rule not needed
- **WHEN** the operator may use sudo for everything without a password
- **THEN** no rule is offered

### Requirement: nono limits writing to the project
With `nono` the agent and `cl9 run` SHALL run inside nono. Both presets SHALL give write access to the project and to what nono's profile
for Claude Code opens; `project` (default) SHALL read the project and installed tools, `global-read` everything. When no rules were
agreed to, or a dry run of nono refuses them on this system, nothing SHALL start and cl9 SHALL pass on what nono says. The host
provides `nono` on PATH; cl9 SHALL NOT install it, and without it nothing SHALL start and cl9 SHALL say that the host has to provide it.

#### Scenario: Not possible on this system
- **WHEN** a project with the preset `global-read` is started on Linux
- **THEN** `cl9 agent start` exits 1 with nono's own message

#### Scenario: Neighbour
- **WHEN** a command run with `cl9 run` in a `nono` project tries to change or delete files of another project
- **THEN** it fails and the files are unchanged

#### Scenario: Agent works as before
- **WHEN** the agent was started inside nono
- **THEN** its state is recognised and `cl9 send` from outside reaches it

### Requirement: The project keeps its rules, the owner agrees to changes
`doctor --fix` SHALL write `.cl9/nono.json` from `[isolation] preset` when it is missing and SHALL NOT change an existing one. `doctor --fix --yes` SHALL show what
changed since the owner last agreed and ask on a terminal; until agreed to, the rules from before SHALL apply. Going from nono to
`none` SHALL need the same agreement.

#### Scenario: Agent asks for more
- **WHEN** a line was added to `.cl9/nono.json` and `cl9 agent start` runs
- **THEN** nono gets the rules from before, and it says that `cl9 doctor --fix --yes` shows the change

### Requirement: start changes nothing
`cl9 agent start` SHALL NOT change the isolation, move a project, or ask about either. When the isolation is not in place it SHALL refuse and
name `cl9 doctor --fix --yes`.

#### Scenario: Not set up, on a terminal
- **WHEN** a project declares `unix-user`, was not set up, and `cl9 agent start` runs on a terminal
- **THEN** it exits 1 without a question, and no file was moved

### Requirement: A project's own user can work
Setup of a Unix user SHALL also show and, after approval, put into its home what the project's parts report as missing there, keeping
what exists. `cl9 agent start` and `cl9 run` SHALL install the declared tools as that user, and SHALL fail, naming them, when a program a part needs
is not in the environment. A login for GitHub SHALL NOT be copied.

#### Scenario: First start
- **WHEN** a project was set up with `cl9 doctor --fix --yes` on a host with git and mise and `cl9 agent start` runs
- **THEN** Claude starts as the project's user without asking anything, and `bd` and `cl9` are on its PATH

#### Scenario: Tool missing
- **WHEN** a needed program cannot be provided
- **THEN** `cl9 agent start` exits 1 with its name, and no session is recorded

### Requirement: Isolation and approval prompts are independent
No isolation SHALL change the agent's flags, and `doctor` SHALL NOT report or change them because of the isolation.

#### Scenario: Every combination
- **WHEN** a project has any isolation, with or without `--dangerously-skip-permissions` among its flags, and `cl9 doctor --fix` runs
- **THEN** the flags are as before
