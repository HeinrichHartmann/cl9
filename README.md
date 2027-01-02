<p align="center">
  <img src="docs/img/cl9.svg" width="96" alt="cl9">
</p>

<h1 align="center">cl9</h1>

<p align="center">
  <b>One agent per project. A fleet of projects. You in charge.</b><br>
  Agent orchestration for personal productivity.
</p>

<p align="center">
  <a href="https://github.com/HeinrichHartmann/cl9/actions/workflows/test.yml"><img src="https://github.com/HeinrichHartmann/cl9/actions/workflows/test.yml/badge.svg?branch=main" alt="test"></a>
  <img src="https://img.shields.io/badge/status-early%20%C2%B7%20shared%20experiment-1f3a5f" alt="status: early">
</p>

> **Early.** cl9 runs its author's daily work, but it is a shared experiment, not a stable product: commands and the
> standard still change. Try it, break it, tell us.

## What is it?

cl9 turns each context of your work, a client, a workshop, your finances, a piece of software, into a **project**: a folder
with **one long-running master agent** that owns it. cl9 gives every project the same shape, runs and sandboxes its agent, and lets
the agents work together, across one laptop or a fleet of machines.

The name is a nod to **Cl**aude Code and Plan **9**.

## Why?

With more than a handful of agents, you drown in context switching: which session was that, where did it put its notes, what is
it doing right now? cl9 answers with structure:

- **Every project looks the same.** Brief, tasks, wiki, secrets and snapshots are where an agent, and you, expect them.
  `cl9 doctor --fix` reconciles a project to the standard.
- **One accountable agent per project.** It has full agency in its folder and hands bigger work to its own subagents. You talk to
  one expert per topic.
- **Sandboxed by default, not in the way.** Wide permissions inside nono or a Unix user of its own, with a way to grant exceptions.
- **Agents that collaborate.** Projects message each other and hand each other tasks: your tax project asks your bookkeeping project
  for the invoices.
- **In your pocket.** Each agent lives in Herdr (desktop and phone), and `cl9d` serves a mobile web UI for all projects: tasks, wiki,
  slides, what every agent is doing, start and stop.
- **Nothing is lost.** Backups of the whole project, conversation included, in a store you own.

## Principles

cl9's design follows a few rules ([all of them](docs/principles.md)):

1. **One project, one place, one master session.** A project is a folder, and it is complete in it.
2. **The master agent is accountable for its project.** Some decisions stay with the owner.
3. **Declared state is reconciled.** `cl9.toml` says what should be; `doctor --fix` makes it so.
4. **Isolation guards against accidents, not sabotage.** Agents keep their agency.
5. **cl9 tends tools, it does not ship them.** Claude Code, Herdr, nono, restic, git: stock, installed by the machine.
6. **Reuse, do not invent.** GitHub issues for tasks, markdown for the wiki, restic for snapshots.

## Quick start

```bash
uv tool install git+https://github.com/HeinrichHartmann/cl9    # cl9 and cl9-gate
cl9 skill install                                             # teach your agents the cl9 skill
cl9 init ~/work/myproject -t development                      # a new project: brief, tasks, wiki
cd ~/work/myproject && cl9 agent start                        # its master agent, in Herdr or tmux
cl9 doctor                                                    # what differs from the standard
cl9 daemon install                                            # the web UI at http://127.0.0.1:8790
```

Needs Python 3.11+, [uv](https://docs.astral.sh/uv/), git and [Claude Code](https://claude.com/claude-code) or OpenCode;
optionally Herdr, [nono](https://nono.sh), [restic](https://restic.net) and `gh`.

## How it works

cl9 works on four layers, the way an operating system does:

| Layer | What cl9 does |
|---|---|
| **1. Project scaffolding** | lays out a project (`cl9.toml`, `AGENTS.md`, its modules) and keeps it to the standard: `init`, `doctor --fix` |
| **2. Agent management** | starts, stops and restarts each project's master agent, in Herdr or tmux; sandboxing (nono, a Unix user of its own) |
| **3. Agent collaboration** | messages with replies (`cl9 send`), tasks for other projects (`task create --to`), and `cl9-gate` out of the sandbox |
| **4. Fleet management** | all your projects at once: the list of them, their state, one command run in each (`broadcast`) |

## Project modules

A project is tended by cl9 through its modules. Every module can be active or inactive, and each has providers to choose from in
`cl9.toml`: one interface, your tools.

- **Tasks**: issue tracking for the project.
  - Commands: `cl9 task list`, `cl9 task create`.
  - Providers: GitHub issues, beads, Todoist, Linear.
- **Wiki**: the project's knowledge, markdown pages with a header schema.
  - Commands: `cl9 wiki list`.
  - Providers: a `wiki/` folder.
- **Slides**: presentations, shown in the web UI.
  - Commands: `cl9 presentation list`.
  - Providers: a `slides/` folder.
- **Secrets**: credentials for the agent and its tools, set in its environment.
  - Commands: `cl9 secrets set`, `list`, `get`.
  - Providers: one file each in `secrets/` (envdir).
- **Backup**: the whole project, conversation included, in a store you own.
  - Commands: `cl9 snapshot create`, `list`, `restore`, `drop`.
  - Providers: restic.
- **Sandboxing**: where the agent may write and read.
  - Commands: configured in `cl9.toml`, applied by `cl9 doctor --fix` and `cl9 agent start`.
  - Providers: nono, a Unix user of its own, none.
- **Screen**: where the agent's terminal lives.
  - Providers: Herdr, tmux.
- **Agent**: the harness of the master agent.
  - Providers: Claude Code, OpenCode.

### The manifest
`cl9.toml` is laid out like a Kubernetes manifest: `metadata` says who the project is, and one `[spec.MODULE]` table configures
each module. A value is a choice; a default is shown as a comment, so the file documents itself
([ADR 0034](docs/adr/0034-manifest-v7.md)).

```toml
apiVersion = "cl9/v7"
kind = "Project"

[metadata]
uuid = "9172f099-8cf6-4a5e-a7c8-35881f4bbe32"
name = "cl9"
purpose = """
The project standard and the tooling every project of the federation runs on: the cl9 CLI, the skill and the web UI.
"""

[metadata.labels]
type = "development"          # development | project | domain | operations | research | publishing
status = "active"             # active | inactive: `cl9 activate`, `cl9 deactivate`

[spec.agent]
provider = "claude"           # claude | opencode
# args = ["--model", "opus"]  # its flags at every start

[spec.screen]
manager = "herdr"             # herdr | tmux | none
# space = "cl9"               # the Herdr space's name; default: the project's name

[spec.tasks]
provider = "github"           # github | beads | todoist | linear | none

[spec.storage]
provider = "github"           # github | git | none
# visibility = "public"
# pages = true                # publish site/ to GitHub Pages
```

It is like editor settings: committed while a repository has essentially one user.

## Commands

```bash
# 1. Project scaffolding
cl9 init [LOCATION] -t <type> [--agent claude|opencode] [--tasks github|beads|todoist|linear|none] [--screen-manager herdr|tmux|none]
                                             # lay out a project and register it
cl9 doctor [--fix] [-v] [--json]             # what differs from the standard; --fix repairs it
cl9 info [--json]                            # this project: uuid, name, type, labels, path, agent

# 2. Agent management
cl9 agent start | stop | restart             # the project's master agent (stop/restart --wait: when its turn has ended)
cl9 agent pin | reset                        # make this session the project's agent; forget the conversation
cl9 run -- <cmd> [args]                      # a command in the project's folder and environment, sandbox included

# 3. Agent collaboration
cl9 send [--force] "<text>"                  # type a message into the master session; the agent replies
cl9 msg ls | show ID | reply ID              # messages to this project and their replies
cl9 task create TITLE [-d TEXT] --to PROJECT # leave a task for another project
cl9-gate send | task | reply | list          # the same from inside the sandbox

# 4. Fleet management
cl9 list [--all] [--json]                    # all projects: name, what the agent is doing, folder
cl9 -p PROJECT COMMAND                       # any command for that project, from anywhere
cl9 broadcast [-p PROJECTS] [-l key=value] CMD   # run `cl9 CMD` in each selected project
cl9 activate | deactivate                    # mark a project active or inactive
cl9 global doctor [--fix]                    # the registry of all projects: is it sound?

# And for you: the web UI and scheduled prompts
cl9 ui | global ui                           # the mobile web UI, for this project or all of them
cl9 daemon run | install [--pin PIN]         # cl9d: the UI for all projects and the scheduled prompts (launchd on macOS)
cl9 cron list                                # each scheduled prompt's next time and last result
```

Every flag is in `cl9 COMMAND --help` and the [guide](docs/guide.md).

## The web UI

`cl9d` serves every project to your phone: tasks, wiki, slides, scheduled prompts, what each agent is doing, and start, stop and
restart behind a PIN.

<p align="center"><img src="docs/img/ui-tasks.png" width="300" alt="The cl9 web UI on a phone: a project's tasks"></p>

## Learn more

- [Guide](docs/guide.md): the full reference: the standard, agents, isolation, secrets, snapshots, scheduled prompts, other
  machines, moving a project.
- [Principles](docs/principles.md) and the design decisions in [`docs/adr/`](docs/adr/).

## Development

```bash
make test      # lint, types, the fast tests; before every commit
make test-all  # all tests; CI runs on every push
make install   # install cl9 and cl9-gate from this checkout
```

How the code is built, and how to test it: [Guide, Development](docs/guide.md#development).
