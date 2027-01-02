# <img src="docs/img/cl9.svg" width="40" align="top" alt=""> cl9

[![test](https://github.com/HeinrichHartmann/cl9/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/HeinrichHartmann/cl9/actions/workflows/test.yml)

**An agent orchestration tool for personal productivity: federate your work across a fleet of agents.**

The name is a nod to **Cl**aude Code and Plan **9**, the operating system; our mark is a navy square with a 9 (🟦 on cl9's Herdr spaces).

With more than a handful of agents running, you drown in context switching. cl9 structures your work into **projects**: bounded
contexts you would tell apart in your own head and switch in and out of. Each is a folder (a git repository, or just files) with
**one master agent** that owns it: it has full agency in its scope and collaborates with you there. More work than one session can
do? The master agent spawns subagents in its own harness; cl9 tends the one session.

Projects can be anything:
- a personal assistant, with invoices, files, mail, calendars and notes;
- a community effort, a gathering or a workshop to organize;
- software, backed by a git repository.

## What cl9 does

It works on three layers, the way an operating system does:

1. **A standard environment for agents.** Every project has the same shape: a manifest (`cl9.toml`), a brief for its agent,
   tasks, a wiki, secrets, snapshots, the cl9 skill. An agent finds its things in the same place everywhere, and no project surprises you.
   `cl9 init` lays one out; `cl9 doctor` checks it against the standard and `cl9 doctor --fix` reconciles it, like a package
   manager's repair loop. cl9 has opinions, and supports several backends (GitHub issues, beads, Todoist, Linear for tasks).
   Snapshots (restic) keep the whole project, conversation included, and `cl9 export` / `cl9 import` move a project and its agent
   to another machine.
2. **Agent management.** A registry of all your projects, here and on other machines. Start, stop and restart each master agent
   (Claude Code or OpenCode, stock) in Herdr or tmux, so they are on your desktop and in the Herdr app on your phone; cl9's
   spaces carry the 🟦. Best practice is a master agent with wide permissions (YOLO mode) inside a sandbox; cl9 sets that up:
   unsandboxed, in nono, or as a Unix user of its own, with a way to grant exceptions when the agent needs them. Sandboxes
   guard against accidents; they do not take away the agent's agency.
3. **Agent-to-agent collaboration**, like IPC between processes. Master agents are the domain experts of their projects, and the
   others consult them: your tax project asks your bookkeeping project for the invoices; a survey asks every project for input.
   cl9 gives them a messaging primitive (`cl9 send`, with replies) and tasks across projects (`cl9 task create --to`); from inside
   a sandbox, through the gate (`cl9-gate`).

And for you, a rich surface to every project: `cl9d` serves a web UI, made for the phone, with each project's tasks, wiki,
slides and scheduled prompts, what each agent is doing, and stop, start and restart behind a PIN.

## Quick start

```bash
uv tool install git+https://github.com/HeinrichHartmann/cl9    # installs cl9 and cl9-gate
cl9 skill install                                             # teaches your agents the cl9 skill
cl9 init ~/work/myproject -t development                      # a new project, with its brief, tasks and wiki
cd ~/work/myproject && cl9 agent start                        # its agent, in your screen manager
cl9 doctor                                                    # what differs from the standard
cl9 daemon install                                            # the web UI on http://127.0.0.1:8790
```

Design: the [principles](docs/principles.md) and the ADRs in [`docs/adr/`](docs/adr/).

## The standard

| Part | Where |
|---|---|
| Manifest: uuid, name, type, advisory parent, master session, screen manager, tools, tasks | `cl9.toml` at the root, committed (cl9's own state in `.cl9/`, gitignored) |
| Day-one brief for the master agent | `AGENTS.md`, with `CLAUDE.md` → `AGENTS.md` |
| Tasks | the issues of the GitHub repository (`gh` on PATH and logged in), beads (`.beads/`, `bd` on PATH), a Todoist project (`td` on PATH and logged in), or a Linear project (`linear` on PATH and logged in) |
| Knowledge | `wiki/index.md`, `wiki/schemas/page.schema.json`, markdown pages with front matter |
| Website | with `[storage] pages = true`: `site/`, published to GitHub Pages by `.github/workflows/cl9-pages.yml` (managed by `cl9 doctor --fix`) |
| Git | observed: upstream sync, uncommitted changes, wiki and `cl9.toml` committed |

A folder is a cl9 project if it has `cl9.toml`. Projects are not nested: `cl9 init` refuses inside a project and around one. A git worktree has the committed `cl9.toml` but is no project of its own: commands in it act on the project around it.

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

### Which project

A project has a `uuid`, made once, and a `name`, the owner's to change. It has no number
([`docs/adr/0026-uuids-and-names.md`](docs/adr/0026-uuids-and-names.md)). Wherever a command takes a project, give its name or the
beginning of its uuid (at least 4 characters); upper and lower case do not matter. It must fit exactly one project, else cl9
lists what fits and does nothing. Lists show 4 characters of the uuid, more where 4 are not unique; `--json` has all of it.

```bash
cl9 broadcast -p math,penny agent start
cl9 task create "Fix the export" --to 77c2
```

Terminals are called after the name and the uuid, such as `math-b0a1`.

### The agent

A project's agent is a conversation; a process is brought up to work on it and ended again ([`docs/adr/0024-agents.md`](docs/adr/0024-agents.md)).

```toml
[agent]
provider = "claude"                          # claude | opencode
args = ["--model", "sonnet"]                 # its own flags, used at every start
```

```bash
cl9 agent start                # resumes the conversation, or begins one (also if it never had a turn); fails if it does not come up
cl9 agent stop | restart       # not while it is working or blocked (--force); restart --outdated: only if its flags have changed
cl9 agent stop --wait [S]      # stop (or: restart --wait) when its turn has ended; gives up after S seconds (600)
cl9 agent pin                  # inside a session you started yourself, or after /clear: make it the project's agent
cl9 agent reset                # forget the conversation; the next start begins a new one
```

### Isolation

`provider` under `[isolation]` in `cl9.toml` ([`docs/adr/0021-isolation.md`](docs/adr/0021-isolation.md)):

| | Writes | Reads | On |
|---|---|---|---|
| `none` (without a node default) | everything | everything | |
| `nono` | the project | the project and the tools | macOS, Linux |
| `nono` with `preset = "global-read"` | the project | everything, also secrets | macOS |
| `unix-user` | its own home | what is open to all users | Linux |

**The node gives the default** ([`docs/adr/0031-node-and-project.md`](docs/adr/0031-node-and-project.md)). On a machine where projects should
all run one way, the operator writes `~/.cl9/node.toml`; cl9 only reads it, and a laptop needs none:

```toml
[isolation]
default = "unix-user"      # none | nono | unix-user: for a project without [isolation] in cl9.toml
[snapshot]
location = "s3:https://ENDPOINT/BUCKET"   # optional: where `cl9 snapshot` puts projects that name no location themselves
```

With a `location` here, every project takes part: `cl9 doctor` reminds of the first snapshot and looks for cache folders. One that shall not says
`[snapshot] provider = "none"`.

A project says `[isolation]` only where it differs. When its `provider` is not the node's default, `cl9 agent start` (also `restart`) asks
once, "NAME runs with none, this node's default is unix-user. Start it so?", and asks again only when either of the two changes. `--yes`
answers, also the one of `cl9 broadcast`; without a terminal and without `--yes` nothing is started. `cl9 doctor` reports a `node.toml` it
cannot read, and then nothing without its own `[isolation]` starts; a project that has one is only warned. Inside nono, which closes the
operator's folder, the provider is nono and an unreadable file is no error.

**nono** ([nono.sh](https://nono.sh)) prevents accidents, not sabotage. The host provides `nono` on PATH: cl9 does not install it, also not through mise, and nothing starts without it.
It needs `nono pull nolabs-ai/claude`. Then
`cl9 doctor --fix` writes `.cl9/nono.json`, a plain nono file that is yours to edit; after a change,
`cl9 doctor --fix --yes` shows it and asks, and the next `cl9 agent start` uses it.
`preset` only chooses the file to start from; for another one, delete `.cl9/nono.json` and run `cl9 doctor --fix` again.

**The gate** ([`docs/adr/0032-the-gate.md`](docs/adr/0032-the-gate.md)). An agent in nono writes only its own project, so `cl9 send` and
`cl9 task create --to` fail there. `cl9-gate`, installed beside `cl9`, is the one way out:

```bash
cl9-gate send PROJECT "TEXT"                    # as `cl9 -p PROJECT send`, named as coming from the agent's project
cl9-gate task PROJECT "TITLE" [-d TEXT | -f -]  # as `cl9 task create --to PROJECT`
cl9-gate reply ID [--status ...] < answer       # as `cl9 msg reply ID`
cl9-gate list [--all] [--json]                  # as `cl9 list`: who is there; the sandbox cannot read the registry itself
```

nono runs it outside the agent's sandbox, unrestricted: its few subcommands are the guard. `cl9 doctor --fix` writes that rule into the
agreed copy of the rules (`.cl9/isolation.agreed.json`), and the next start uses it. A reply to another project's message reaches that
project too, and its idle agent is told. There is no `--force` and no `--public` through the gate.
Only projects of this machine, and no project with a Unix user of its own, for now.

**A Unix user of its own.** With `provider = "unix-user"` under `[isolation]` in `cl9.toml`, a project runs as a Linux user of its own in
`/home/cl9-NAME/FOLDER`. That user stays the same when you rename the project. The host needs `sudo`, `acl`, git, Claude Code for all users, and [mise](https://mise.jdx.dev).

```bash
cl9 migrate isolation unix-user          # shows the commands that need root, asks, moves the project, sets it up
sudo "$(command -v cl9)" migrate isolation unix-user     # the same without asking
cd /home/cl9-NAME/FOLDER && cl9 agent start
```

A running agent first writes down what is in work, is stopped, and is started again in the new place
([`docs/adr/0027-migrations.md`](docs/adr/0027-migrations.md)). After a failure the same command goes on. `cl9 doctor --fix --yes` moves nothing;
for a project that is set up it repairs what the user's home lacks and the sudo rule.

**The way back**, `cl9 migrate isolation none --to PATH`, moves the folder to PATH, which must not exist or be empty, and makes it
yours again. The Linux user stays, with its home. From then on what the agent wrote into the folder, such as git hooks or
`.envrc`, runs as you.

Always do this from the same account of yours, a normal user with `sudo`, not root. cl9 gives that account access to the
project and offers a sudo rule that lets it act as the project users, and only as them, without a password.

It also fills the new home ([`docs/adr/0022-tools-and-home-of-a-project-user.md`](docs/adr/0022-tools-and-home-of-a-project-user.md)): answers to
Claude's first questions, the name for commits, the key named in `core.sshCommand`, cl9's skill. The tools come from mise at the first
`cl9 agent start`, which takes a moment. `CLAUDE_CODE_OAUTH_TOKEN` is passed on when the terminal has it; otherwise log in to Claude once as that
user. For GitHub, see Secrets.
The conversation does not move along; a new one begins.

### Secrets

With `provider = "envdir"` under `[secrets]`, the default for new projects, there is one file for each secret, `secrets/NAME` in the project's
folder: the file's name is the variable, its content the value
([`docs/adr/0029-trusted-disk-and-secret-files.md`](docs/adr/0029-trusted-disk-and-secret-files.md)). `cl9 agent start` and `cl9 run` set them all for
what they start; one line end at the end of a file is left out. A file whose name cannot be a variable, such as `server.pem`, is not set, nor is one with NUL bytes or too large for one (about 128 KB), and
hidden files are no secrets. `cl9 init` and `cl9 doctor --fix` make the folder, with a `.gitignore` of its own, so that git takes nothing of it.
A folder `secrets` that has files and not that `.gitignore` is left alone, and `cl9 doctor` says so. With `provider = "none"`, which a manifest
without `[secrets]` means, cl9 does none of this.

```bash
cl9 doctor                                      # says which credentials are missing and where to get them
cl9 secrets set GH_TOKEN                         # asks for one line without showing it, or reads stdin (`< FILE`)
cl9 secrets set REGION=eu-1                      # also NAME=VALUE: the value is then in your shell's history and visible in the process list
cl9 secrets list
cl9 secrets get GH_TOKEN                         # prints it
```

The files are not encrypted: cl9 relies on the machine's disk for that. They belong to the user the project runs as, for that user only
(`cl9 doctor --fix` corrects it), and an agent can read all secrets of its project. Writing a file yourself is as good as `secrets set`.
With `-p` the commands also work for a project on another machine, `set` and `list` under `cl9 broadcast` for several; the value goes there on stdin.

### Snapshots

A snapshot is a copy of the whole project, taken with [restic](https://restic.net) 0.17 or newer while it runs, if its manifest says where to
([`docs/adr/0028-backup.md`](docs/adr/0028-backup.md), [`docs/adr/0031-node-and-project.md`](docs/adr/0031-node-and-project.md)):

```toml
[snapshot]
provider = "restic"                                   # none | restic (default none)
location = "s3:https://s3.example.com/my-backups"     # full restic URL: s3:, rest:, sftp: or an absolute path
```

The password and the bucket key are **the owner's** (cl9 never makes one) and come **from outside**: restic inherits the environment
of whoever runs `cl9 snapshot`, as it is, so the project and its agent need not hold them
([ADR 0031](docs/adr/0031-node-and-project.md) §6).

Set them for the command only, never in the shell's profile, where every agent started from that shell would have them: a small wrapper
of your own, readable by you alone, does it.

```bash
#!/bin/sh
# ~/bin/cl9-store: `cl9-store -p planets snapshot create`
export RESTIC_PASSWORD_COMMAND='pass show restic'            # or RESTIC_PASSWORD_FILE, or RESTIC_PASSWORD; without it nobody can restore
export AWS_ACCESS_KEY_ID=… AWS_SECRET_ACCESS_KEY=…           # these two for s3:
exec cl9 "$@"
```

The first snapshot shows the size and asks. `cl9 import` starts no agent. But a `cl9 agent start` from a shell that has these variables hands
them to the agent, and to the screen manager's server where that starts it: start agents from a shell without them.

- A project that is to snapshot itself (a scheduled run on a node) gets its own as [secrets](#secrets), an explicit grant:
  `cl9 -p planets secrets set SNAPSHOT_RESTIC_PASSWORD` (and `SNAPSHOT_AWS_ACCESS_KEY_ID`, `SNAPSHOT_AWS_SECRET_ACCESS_KEY`).
  They are supplied like any secret, `SNAPSHOT_X` as `X`. Never have both.
- A project with a user of its own (`unix-user`) is not reached by your environment (`sudo` drops it): it needs the secrets.
- On another node, the environment there counts.

| Command | Does |
|---|---|
| `cl9 snapshot create [--force] [--yes]` | take one now, into `<location>/<uuid>`; the first run shows the size and makes the repository after a yes on a terminal, or with `--yes` |
| `cl9 snapshot list` | the snapshots: ID, time, size |
| `cl9 snapshot restore [ID]` | put the project back as the latest, or ID, has it; see below |
| `cl9 snapshot drop SNAPSHOT-ID` | delete one snapshot and what only it needed; asks on a terminal |

- **Restore** replaces the project in place: the snapshot is unpacked into `.<folder>.cl9-restoring` beside it, then the two change
  places. The folder from before stays as `.<folder>.cl9-before-<UTC time>`, with what snapshots leave out; remove it when you are sure.
  Refused while the agent runs, and for a project with a user of its own. Restoring elsewhere is `cl9 import`; for
  checking a repository, use restic itself: `restic -r <location>/<uuid> restore latest --target DIR`, `… check`, `… forget`.
- **In it**: the folder with uncommitted work, `.git`, `.cl9` with local tickets, the secrets (encrypted by restic, like all of it), the agent's
  conversation and notes, and the harness's name and version. Claude Code: the recorded conversation, `memory/` and the file checkpoints.
  OpenCode's conversation cannot be taken; `create` says so.
- **Left out**: `.cl9/local`, folders that a tool has marked with a `CACHEDIR.TAG`, and what `.resticignore` at the root says. That file is
  the one list (commit it), in [restic's exclude-file syntax](https://restic.readthedocs.io/en/stable/040_backup.html#excluding-files). A name
  (`dist`) counts at any depth, for files too (`dist/*`: only what is in folders called so); a path (`web/dist`) wherever a path ends so; `!web/dist` takes it back; the last line that
  matches counts. `$PWD/dist` is only the one at the top of the project. A leading `/` is a path on the disk, so write none. git's own folder stays whole.
- **Cache folders** (`.venv`, `node_modules`, `__pycache__`, `.terraform`, `.cache`, `build`, `dist`) each have to be decided about there:
  excluded, or kept with a `!` line. `cl9 doctor` names the others and `--fix` excludes what is in them (`node_modules/*`, before the `!`
  lines; a file called `build` stays); `create` stops on them, `--force` takes them along. A project without snapshots is asked nothing.
- A folder of the conversation or notes that is itself a symbolic link is not copied, and `create` warns.
- `create` ends with the files that were new or changed, the bytes added, the total size and the cache folders left out.
- When some files could not be read, the run fails and its snapshot is marked `incomplete`; `list` shows that and `restore` says it.
- restic runs as the user the project runs as.
- After a restore, the secrets are in `secrets/` again, for their owner only. `.cl9/restored/` has the conversation and notes
  (`conversation/`), the harness and its version (`harness.json`) and, with beads, an export of the tickets (`tickets.jsonl`). A copy of beads'
  database made while it was written may not open; then, in the project's folder:
  `mv .beads/embeddeddolt .beads/damaged && bd bootstrap --yes && bd import .cl9/restored/tickets.jsonl`.
- `cl9 doctor` says what is missing and how the last run went; it never contacts the repository. Nothing is scheduled or expired by itself.
- If the password is lost, the snapshots are lost. Projects with the same password and a key that reaches both can read each other's snapshots,
  secrets included.

### Scheduled prompts

`cl9 daemon run` sends the prompts of `$CL9_HOME/cron.toml` to the projects' master agents
([`docs/adr/0018-daemon-and-scheduled-prompts.md`](docs/adr/0018-daemon-and-scheduled-prompts.md)). Only the owner writes this file;
cl9 reads it, and there is none in a project.

```toml
[morning]
cron = "30 7 * * mon-fri"    # five fields, local time
to = "status=active"         # one label, as `broadcast -l` (not `node`); or whole uuids, comma-separated; or "all". No names.
text = "Morning routine: check open tasks and tell me what needs me."
```

A due prompt goes the way of `cl9 send`, under the message id `<entry>-<UTC time>` (`cl9 broadcast msg show <id>` collects
the replies). It is sent when the agent is ready, that is, when its status hook has reported and its process runs; during a
turn Claude queues it. While the agent does not run, cannot be reached or asks the owner something, the prompt waits; after 3
hours it is outdated and dropped. No agent is started. A prompt is sent at most once; a waiting one follows later changes of the
schedule. `cl9 cron list` and the UI for all projects show what happened, and `~/.cache/cl9/audit.jsonl` has every event (at most
10,000, of 30 days; with `CL9_HOME` set, logs are in `$CL9_HOME/cache`).

`cl9 daemon run` also serves the web UI for all projects, by default to this machine only. The owner's `$CL9_HOME/daemon.toml`
says where; a change needs a restart (`cl9 daemon install`):

```toml
port = 8790
listen = ["127.0.0.1", "100.64.0.1"]    # e.g. this machine and its address in your private network
```

Reading needs no login: whoever reaches a listed address can read all projects (the actions need the PIN, below). `0.0.0.0` is refused. An address that is not there yet,
or whose port is taken, is tried again.
On another system than macOS, run `cl9 daemon run` under your own supervisor.

**Stop, start and restart from the UI** ([`docs/adr/0033-ui-agent-actions.md`](docs/adr/0033-ui-agent-actions.md)). The project selector lists the
running agents (and the open project); its first entry is "All projects": every project by what its agent does (blocked, working, idle, stopped). The buttons need a PIN of 4 to 12 digits,
given as `cl9 daemon run --pin PIN`, as `CL9D_PIN`, or to `cl9 daemon install --pin PIN`, which writes it into the launchd agent's file
(mode 600; a later `install` keeps it, `--pin ""` removes it; `daemon status` says whether one is set). Without a PIN the buttons are greyed out.
The browser asks for it once per device. Stop and restart wait for the turn to end and can be cancelled while they wait; they do what
`cl9 agent stop --wait` and `restart --wait` do. For projects on other machines they are greyed out too. The PIN guards against accidents, not against
someone who can read your files; the UI speaks plain HTTP, so keep it to this machine and your private network.

Types: development, project, domain, operations, research, publishing.

## Projects on other machines
```
cl9 registry import ssh://server                    # all projects of that machine; shows them and asks
cl9 registry import 'ssh://server/~/Projects/*'     # or a folder or a pattern, here or there
cl9 list                                            # everything in one list
cl9 -p planets agent start                          # runs there; so does any other command about one project
cl9 init ssh://server/~/Projects/new -t project     # makes a project there and adds it here
cl9 registry list                                   # what is registered, its state and when each was last reached; asks nobody
cl9 registry refresh                                # looks at every project and notes which are there and which are not
cl9 registry retire ssh://server                    # that machine is gone: its projects read as stopped, and stay known
cl9 registry forget UUID                            # stop tracking a project; its files stay
```
- It needs SSH access that works without a question, and cl9 on the other machine (`~/.local/bin` is searched too). Nothing else runs there.
- Each machine has a registry of its own, and they are never synchronized. A project made elsewhere appears here after an import.
- If a project has moved, commands for it stop with an error, and importing it again offers the new location. Only `cl9 init`, `cl9 import` and `cl9 registry import` add projects.
- A project's state is read from what was last observed, never set: active, stopped (not there, or its machine retired; `cl9 list --all` shows them) or unknown (its machine did not answer). One uuid active at two locations is an error that `list` and `doctor` report; cl9 does not choose.
- `cl9 --local` leaves other machines out. The schedule is about the projects of its own machine.
- `cl9 export` and `cl9 import` move a project to another machine, see "Moving a project".
- `cl9 global ui` and cl9d show these projects too; the selector says the machine, and which are not reached. While a project is open, its machine runs `cl9 _watch`, which
  only reads; it ends some minutes after the last browser left. cl9d cannot answer a question of SSH's: a key that needs a passphrase means "not reached". The UI still has no login.

## Broadcast
`-p` is for one project (`-p A -p B` and `-p A,B` are errors), `cl9 broadcast` for several: all projects of the registry, also on other machines.
```
cl9 broadcast doctor                                        # every project, wherever it is; --local: this machine only
cl9 broadcast -l type=development -l node=server doctor     # several -l have to match all
cl9 broadcast -p math,penny agent start                     # by name or beginning of the uuid
cl9 broadcast -p math,penny secrets set API_KEY             # asks once, or reads stdin once
```
- `-l` knows `type`, `status`, a project's own `[labels]`, and `node`: the server's name as in its location, for this machine its short host name. No project sets `node` itself. What a project elsewhere says of itself is asked from its machine each time.
- A changing command shows all projects with their node and asks once (`--yes` skips that). Every machine needed is asked first: if one is not reached, a project is not at its location, one uuid is in several places or the cl9 there is too old, nothing runs. `--keep-going` runs the others and names what was left out.
- A reading command goes on without them and says so. In both cases the exit code is then 1.
- On another machine the command runs as with `cl9 -p`, without a terminal: what needs a person there does not run. `-f FILE` names a file here, so it goes with local projects only.
- `secrets set` and `secrets list` work under broadcast, `secrets get` does not. The value goes to other machines by stdin only.
- Of `snapshot`, `create` and `list` work under broadcast, `restore` and `drop` do not.

## Moving a project

A move is `cl9 export` here and `cl9 import STORE/UUID` there; nothing is copied by hand
([`docs/adr/0031-node-and-project.md`](docs/adr/0031-node-and-project.md) §3). Both are the operator's
commands, typed outside the project, and both use [restic](#snapshots) with your credentials:

```bash
cl9-store -p planets export --to s3:https://s3.example.com/my-backups   # ends the agent, takes a snapshot; prints STORE/UUID
cl9-store import s3:https://s3.example.com/my-backups/UUID              # here, or on a node: add ssh://server, or run it there
```

- **Export** stops the agent (`--force` when it is working or waits, or cache folders are undecided), takes a snapshot (`--to`, else the project's `snapshot.location`),
  notes the project as not there in the registry and marks the folder (`.cl9/exported.json`): cl9 starts nothing in it, and `cl9 doctor`
  says where it went. The snapshot is tagged `exported`. `--delete` removes the folder, once the snapshot is listed; what `.resticignore`
  excludes and `.cl9/local` are lost with it, and are printed. `--yes` answers the two questions: the first snapshot, and the removal. `cl9 import DIR` opens an exported folder again, after a yes; it refuses when
  the export was imported already, the store has a newer snapshot, or the store cannot be read (`--force`).
- **Import** claims the export: it removes the snapshot's `exported` tag, so one export is imported once, and it needs write access to the
  store. It unpacks the latest snapshot and places the project by that machine's `~/.cl9/node.toml`: at `--to DIR`;
  where projects have a user of their own, no `--to` is needed: it makes the user as `cl9 migrate isolation unix-user` does (the commands as root are shown and
  asked). It puts the conversation where Claude Code looks for the new folder and registers the project; it starts nothing, `cl9 agent start`
  does that and resumes the conversation. It refuses when the newest snapshot is not an export that waits for its import (the project
  may still be active elsewhere; `--force`), and while the uuid is active elsewhere (`cl9 registry refresh` notes what is gone; `--force` does not pass this), inside or around a cl9 project, and with a
  harness older than the one that wrote the conversation.
- Over `ssh://`, the other machine's own environment has to have the credentials: yours are not sent.
- A clone or a copy of a project is registered with `cl9 import DIR`.

## Development

```bash
make test    # the fast tests
make lint    # ruff
make install # uv tool install
```

A project is made of parts (storage, environment, wiki, tasks, presentations, screen, agent), each run by a provider:
[`docs/adr/0016-project-and-providers.md`](docs/adr/0016-project-and-providers.md). The rules for a new provider are in
`src/cl9/parts.py`; `tests/unit/test_architecture.py` checks them.

## UI

The `cl9 ui` frontend is a Vue 3 + Vite app in `ui/`. Node is needed only to build it: `make ui`
(`npm ci` + `vite build`) writes it into `src/cl9/ui/static/`, which is committed and served by the
Python server. Dev mode: run `cl9 ui --port 8790 --no-open`, then `make ui-dev` (Vite proxies `/api`
and `/files` to it; `CL9_UI_API` overrides the target).

## Testing

```bash
make test    # typecheck (pyright on src), then the fast tests: unit, and short end-to-end ones
make test-all  # typecheck and all tests, 5 at a time at most (JOBS=2 for fewer); CI does this
make typecheck  # pyright on src only
make e2e     # only the end-to-end tests (-m e2e)
make e2e-real  # the tests against the real bd (marked real_bd; not in make test or CI)
make smoke     # all tests against the real tools: bd, restic, nono (real_*); before a release, never on CI
```

A file of tests that take long is marked `pytestmark = pytest.mark.slow`. Run the one you work on by its name: `uv run pytest tests/e2e/test_snapshot.py`.

End-to-end tests run the working tree's `cl9` as a subprocess against throw-away projects, with real
git, a fake Claude (`tests/e2e/bin/fake-claude`), a fake bd (`tests/e2e/bin/fake-bd`) and a private
tmux server. They are isolated only through `CL9_HOME`, `CL9_SKILL_HOME`, `CL9_CLAUDE`, `CL9_BD`, `CL9_NONO`,
`CL9_BIN` (the cl9 the fake Claude replies with), `CL9_LAUNCHCTL` (a fake), `CL9_LAUNCH_AGENTS` (a folder in the sandbox), `CL9_DAEMON_ROUND` (seconds between two rounds of the daemon), `CL9_TMUX` (the private tmux socket), `CL9_TMUX_CONF` (`/dev/null`: tmux `-f`) and `CL9_HC` (a stub that fails) (never `HOME`), and are skipped when `tmux` is missing. `make e2e-real` builds the
playground with the real `bd` (skipped without it). To extend the harness, use the `sandbox` fixture
(`sandbox.project(...)`, `playground(sandbox)`, `old_project(sandbox)`, `sandbox.cl9(...)`, the `tmux`
fixture) and add a stage to `tests/e2e/test_lifecycle.py`. Philosophy:
[`docs/adr/0007-testing-philosophy.md`](docs/adr/0007-testing-philosophy.md); contract:
`openspec/specs/e2e-harness/spec.md`.
