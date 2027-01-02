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
- **Nothing is lost.** Snapshots of the whole project, conversation included; `cl9 export` and `cl9 import` move a project and its
  agent to another machine.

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

cl9 works on three layers, the way an operating system does:

| Layer | What cl9 does |
|---|---|
| **1. A standard environment** | `cl9.toml`, `AGENTS.md`, tasks, `wiki/`, `secrets/`, snapshots; `init` lays it out, `doctor --fix` keeps it so |
| **2. Agent management** | a registry of all projects, here and on other machines; start, stop, restart; sandboxing (nono, Unix user) |
| **3. Agent collaboration** | messages with replies (`cl9 send`), tasks for other projects (`task create --to`), and `cl9-gate` out of the sandbox |

## Commands

```bash
# 1. A standard environment for agents
cl9 init [LOCATION] -t <type> [--parent P] [--agent claude|opencode] [--agent-args ARGS] [--tasks github|beads|todoist|linear|none] [--storage git|github|none] [--screen-manager herdr|tmux|none] [--dry-run]
                                                               # create what is missing and register; refuses on a cl9 project
cl9 doctor [PATH] [-v] [--strict] [--fix] [--json]             # what differs from the standard and the manifest (alias: cl9 lint); --fix migrates and repairs
cl9 info [--json]                                              # this project: uuid, name, type, labels, standard, path, master state
cl9 activate | deactivate                                      # set label status=active|inactive in this project
cl9 task|wiki|presentation list [--json]                       # this project's tasks (--all: closed too), wiki pages, presentations
cl9 secrets set NAME | list | get NAME                         # the project's secrets, one file each in secrets/; see Secrets
cl9 run -- <cmd> [args]                                        # run a command in this project's folder and environment
cl9 snapshot create | list                                   # the whole project, with restic and the password and key of whoever runs it; see Snapshots
cl9 snapshot restore [ID] | drop SNAPSHOT-ID
cl9 export [--to STORE] [--delete] [--force] [--yes]           # take the project off this machine, see "Moving a project"
cl9 import STORE/UUID [ssh://NODE] [--to DIR] [--yes] [--force] | DIR    # open it here or there; or register a folder with cl9.toml, such as a clone
cl9 migrate tasks github [--public] [--retry-for 30m]        # carry all beads tickets over to GitHub issues, closed ones too; asks first; waits out rate limits
cl9 global doctor [--fix]                                       # registry health; removes nothing

# 2. Agent management
cl9 agent start|stop|restart|pin|reset                         # the project's agent, see below
cl9 migrate isolation unix-user | none --to PATH            # give the project a Linux user of its own, or bring it back; asks first

# 3. Agent-to-agent collaboration
cl9 list [--all] [--json]                                      # the projects (--all: stopped ones too), also on other machines: name, uuid, what the agent is doing, folder
cl9 -p PROJECT COMMAND                                         # run a command for that project from anywhere, wherever it is
cl9 registry import LOCATION... | list | refresh | retire ssh://NODE | forget UUID
                                                               # the projects this machine knows, see "Projects on other machines"
cl9 broadcast [-p PROJECTS] [-l key=value]... [--local] [--yes] [--keep-going] [--json] <cmd> [args]
                                                               # run `cl9 <cmd>` in each selected project (info, doctor: no prompt), see "Broadcast"
cl9 send [--force] "<text>"                                    # type text + a reply instruction into the master session (refused while it is working/blocked); prints the msg id
cl9 msg ls|show <id> [--json]                                  # messages sent to this project and their replies; `msg reply <id> [-f FILE] [--status done|partial|declined]` writes one
cl9 task create TITLE [-d TEXT | -f FILE] [--to PROJECT] [--public]
                                                               # add a task here, or leave one for another project (GitHub issues, beads); --public: where everybody can read it
cl9-gate send PROJECT TEXT | task PROJECT TITLE | reply ID | list  # the same from inside the sandbox, see "nono" below

# And for you: the web UI and scheduled prompts
cl9 ui [--host HOST] [--port PORT] [--no-open]                # mobile web UI: tasks, wiki, slides/, live via SSE; read-only; no Node at runtime
cl9 global ui [--host HOST] [--port PORT] [--no-open]         # the same UI for every project of the registry, project selector on the logo
cl9 daemon run [--pin PIN]                                     # cl9d: the UI for all projects (port 8790) and the scheduled prompts
cl9 daemon install [--pin PIN] | uninstall | status            # the same as a launchd agent (macOS): at login, and again when it ends
cl9 cron list [--json]                                         # each scheduled prompt's next time and last result per project
```

`cl9 doctor` and `cl9 global doctor` warn when the project's folder, `$CL9_HOME` or the swap is not on an encrypted disk: on Linux a `crypt` device below the
file system (LUKS), on macOS FileVault; what lies in memory only, such as zram swap, needs none. Where they cannot tell, such as in a container or on a network file system, they say so. It is
a warning only: the exit code stays as it is, also with `--strict`, and `--fix` does not change it. Encrypting the disk is up to you; for a recommended setup see the
appendix of [`docs/adr/0029-trusted-disk-and-secret-files.md`](docs/adr/0029-trusted-disk-and-secret-files.md).

Global state lives in `$CL9_HOME` (default `~/.cl9`; the project index is `index.toml`). Skills install under
`$CL9_SKILL_HOME` (default `HOME`).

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
