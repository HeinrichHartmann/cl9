# ADR 0025: Remotes: projects on several machines, without a controller

**Date**: 2026-12-30, rewritten the same day
**Status**: Accepted; nothing built
**Replaces**: the first version of this ADR, "one controller, and workers" (in git: `adr/0025-cluster.md`)
**Changes**: 0005 (`cl9 list`, `-p` and `broadcast` reach projects on other machines), 0016 §4 ("cl9 does not start cl9" gets one exception)
**Builds on**: 0026 (uuids and names), 0015 and 0016 (unknown is not missing), 0021 (the operator), 0024 (the agent is a conversation)
**Related**: issues #65 (the first proposal), #69 (moving a project), #68 (changing a provider), #71 (recovery), #64 (tools per machine); cl9-45k, cl9-bhd (login for the web UI)

## Context
cl9 sees one machine. Projects run on others too, such as a server that stays on when the laptop is closed. The first version of this ADR made the laptop the
authority over all of them. That raised questions that only exist because of the authority: which machine it is, how it learns that a project has moved on
another one, what a machine may still do alone, and what happens while the laptop sleeps.

## The idea
**Every machine is complete by itself. A remote is a name for another one.** This is how git does it. Each cl9 is the authority for the projects in its own index, and
for nothing else. To see or change a project elsewhere, it asks the cl9 there, over SSH.

There is no controller, no worker and no shared state. Seeing all projects is a view, not a right: two laptops and a server can each have another one.
**A machine without remotes works as today: no new file, no new step, no SSH.**

## Decision

### 1. Remotes: `~/.cl9/remotes.toml`
```toml
[remotes.server]
ssh = "server"                   # a host for ssh: address, user and key are in ~/.ssh/config
cl9 = "/home/ops/.local/bin/cl9" # optional: a command over SSH often has a shorter PATH
```
- The account SSH logs in to is the operator of that machine (0021 §5).
- `cl9 remote add NAME --ssh HOST` connects once, checks that cl9 answers, and writes the entry. `cl9 remote list` shows which are reached, and their cl9 version.
  `cl9 remote remove NAME` forgets one. Nothing is written on the other machine; it does not know that it is somebody's remote.

### 2. The index stays local
- `index.toml` has local projects only, as today. `init`, registering, and the move into a home of its own (0021) change the index of the machine they run on. They need nobody else.
- **No machine stores where a project is on another one.** It asks for the project by uuid, and the machine there finds the folder in its own index. So a project
  that moves within its machine is found as before.
- What a remote last answered is kept in `~/.cl9/state/`. It is a cache: it can be deleted, and nothing is decided by it alone.

### 3. Asking and acting
Both are the other machine's own cl9:
```
ssh server -- cl9 --local list --json
ssh server -- cl9 --local -p 25404251-2375-… agent start
```
| Command | |
|---|---|
| `cl9 list` | the local projects and those of all remotes, asked at the same time; says which machine each is on |
| `cl9 -p NAME CMD` | runs CMD for one project, wherever it is |
| `cl9 broadcast …` | the selected projects of all machines, one connection for each |
| `cl9 --local …` | this machine only |

- **`--local` is also what ends the chain**: a machine that is asked answers for its own projects, never for its remotes.
- **Which project** (0026): the name or the beginning of the uuid must fit exactly one of the projects cl9 knows, the local ones and those in the cache. Only if none fits are the remotes
  asked again. So a command for a local project does not wait for the network. What is sent is always the whole uuid; if the machine no longer has it, cl9 says so and does nothing.
- **The same uuid on two machines** is a conflict. `cl9 list` shows it, and `-p` refuses with both places. cl9 never picks one.
- Arguments are quoted once, in one place. Exit code, output and `--json` come back unchanged. SSH's own 255 means "not reached".
- Where a command asks for something, such as `doctor --fix --yes` for root, it gets a terminal (`ssh -t`). Without one it does not run, as today.
- SSH keeps the connection open between commands (ControlMaster). Measured from a laptop to a server: 700 ms for a new connection, 115 ms on an open one.
- A `Project` stays a real local folder (0016), and no provider learns about SSH. "cl9 does not start cl9" has one exception: on another machine, in one module.

**Versions may differ.** A command runs completely in the other machine's cl9. Only `list --json` has to be understood on both sides: fields are added to it, never renamed or removed.

### 4. When a machine is not reached
**Not reached is not missing.** `cl9 list` shows its projects from the cache as "not reached", with the time they were last seen. `broadcast` reports them and goes on with the
others. Each machine gets a short time limit. Nothing is removed, repaired or started elsewhere because of it.

If the connection breaks during a command, cl9 says that it does not know whether it was carried out. It does not try again by itself.

### 5. Agents, messages and the schedule
- An agent runs in the terminal manager of its machine and goes on when SSH ends. `cl9 global doctor` checks there that the host does not end a user's processes at logout.
- `cl9 -p NAME send TEXT` runs next to the agent, so the check whether it can take the message happens there. `cl9 -p NAME agent attach` shows its terminal.
- **Each machine schedules its own projects only.** `all` or a label in `cron.toml` means local projects, and cl9d never sends over SSH. Having a project in view gives no part in its
  schedule, so no prompt is delivered twice, and a server's schedule runs while the laptop sleeps.
- Logins do not travel: Claude and GitHub have to be logged in on each machine. No variables are passed on.
- Messages between agents do not use this: SSH as the operator is far more than the right to write to somebody. They get an ADR of their own.

### 6. Who can reach what
- **SSH decides, and it is all or nothing**: whoever can log in as a machine's operator can do everything cl9 can there. Agents without isolation can use the operator's key.
  This is accepted: we trust them (0021 §6).
- For a machine that shall only look, SSH can limit a key to one command, `cl9 --local list --json`. That is set up in `authorized_keys`, not in cl9.
- Agent forwarding is off (`ForwardAgent=no`), whatever `~/.ssh/config` says.
- What a remote's `list` answers is data: control characters are removed, and nothing in it is run.
- The web UI shows local projects only. Its login (cl9-bhd) comes before it shows others.

### 7. A project has one home; moving it is a command
A project is on the machine whose index has it. It never moves by itself, and `doctor` never moves it to another machine. Moving (#69) is an explicit command with a plan and a
handover by the agent, and gets its own ADR. Two things follow from this one: the project keeps its uuid, and it leaves the old machine's index before its agent starts on the
new one, so that there are never two.

## Considered and rejected
- **One controller with the only list of projects** (the first version): see Context. What it gave, one place that knows everything, is not needed by one owner with a few machines.
- **Remote projects in the index** (`path = "ssh://server/home/finance"`), with `import` and `refresh`: a copy of what the other machine knows, which goes stale when it moves a project.
- **A daemon with an API on each machine**: a second way to log in, versions to keep compatible, one more thing that has to run.
- **Mounting folders of other machines**: git, SQLite and locks suffer, and processes and terminals would still be on the other side.
- **SSH inside the providers**: every provider and every file access would have two ways.
- **A uuid for each machine**: nothing needs it. Commands carry the project's uuid, so an address that leads to another machine by now does no harm.
- **Kubernetes, Nomad or similar**: they place replaceable processes. A project is a folder with a history.

## Consequences
+ Nothing has to be always on, and no machine is special.
+ Hardly any new machinery: a list of names, one option, one way to run a command.
- **No machine is sure to know every project.** One on a machine that is nobody's remote is seen only there.
- A name can become ambiguous when a remote is added; then the uuid says which.
- Each machine has its own `cron.toml`, needs cl9d for it, and is updated by itself.
- Machines differ. On NixOS, prebuilt programs do not start without nix-ld, so mise does not work there as it is, and `unix-user` expects `/bin/bash` and `/etc/sudoers.d`.
  `cl9 global doctor` should say what a machine lacks.

## Steps
Each its own pull request, usable by itself:
1. `cl9 remote add / list / remove`, `cl9 list` across machines, `cl9 -p`, `--local`.
2. `broadcast` across machines.
3. `agent attach`; what `global doctor` checks about the machine.

Later: `init` on another machine, the web UI across machines (after cl9-bhd), moving a project (#69).
