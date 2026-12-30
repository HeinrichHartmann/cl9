# ADR 0025: One registry of locations: projects here and on other machines

**Date**: 2026-12-30, rewritten twice the same day
**Status**: Accepted; being built: `openspec/changes/add-registry`
**Replaces**: "one controller, and workers", then "remotes by name" (both in git)
**Changes**: 0005 (the index may name a project on another machine; `list` and `-p` reach it), 0016 §4 ("cl9 does not start cl9" gets one exception)
**Builds on**: 0026 (uuids and names), 0015 and 0016 (unknown is not missing), 0021 (the operator), 0024 (the agent is a conversation)
**Related**: issues #65 (the first proposal), #69 (moving a project: 0027), #71 (recovery), #64 (tools per machine); cl9-bhd (login for the web UI)

## Context
cl9 sees one machine. Projects run on others too, such as a server that stays on when the laptop is closed. A first design made the laptop the authority over all of them, and
most of its questions came from that: which machine it is, how it learns of a move, what happens while it sleeps.

## The idea
**The registry says which projects this machine knows, and where each one is.** It is today's index; a location may now be on another machine. Every machine is complete by itself and
has a registry of its own. There is no controller and no shared state: seeing a project is a view, not a right.

A machine that knows only its own projects works as before and never starts SSH.

## Decision

### 1. Locations
```
~/Projects/math                a folder here
ssh://server/home/me/math      a folder there
ssh://me@server/~/math         with a user; ~ is that user's home. A port goes after the server, as usual
```
`server` is an address or a name from `~/.ssh/config`. There is only this form: `me@server/math` is a valid name of a folder here.
The account is the operator of that machine (0021 §5).

### 2. Commands
| | |
|---|---|
| `cl9 registry import LOCATION…` | adds what is there: see below |
| `cl9 init LOCATION` | makes a project there and adds it. On another machine its own cl9 makes it, and registers it there too |
| `cl9 list` | the registry, with what each agent is doing. A column says the machine as soon as there is another one |
| `cl9 -p NAME CMD` | runs a command for one project, wherever it is |
| `cl9 --local …` | only this machine |
| `cl9 migrate location LOCATION` | moves a project (0027), and changes the registries |

**`import` takes one or more locations:**

| Location | Adds |
|---|---|
| a project's folder | that project |
| a pattern, `~/Projects/*` or `'ssh://server/~/Projects/*'` | every project it fits; other folders are passed over |
| `ssh://server` | all projects in that machine's own registry |

It shows what it found and asks; projects that are known already are not asked about. It changes nothing in the projects or on the other machine. A pattern for another machine is
quoted, or some shells refuse it; one for this machine may be expanded by the shell, which is why several locations are allowed.

**There is no command to remove an entry.** It goes when the project is gone: `cl9 global doctor --fix --yes`, which asks the other machine first.

### 3. What the registry holds
```toml
[[project]]                      # here, as before
uuid = "b0a1…"
path = "/home/me/Projects/math"

[[remote]]                       # there
uuid = "2540…"
location = "ssh://server/home/me/planets"
name = "planets"                 # as last seen, with the time, for when the machine is not reached
seen = "2026-12-30T14:00:00+01:00"
```
**The uuid says which project, the location only where to look.** The two kinds are apart in the file, so that nothing takes a path on another machine for one here. Before a command the
other machine checks the uuid. When the project has another place there by now, its cl9 finds it in its own registry, and the entry here is corrected.

**The same uuid in two places is an error.** cl9 shows both and picks none.

### 4. Asking and acting
Both are the other machine's own cl9, over SSH:
```
ssh server -- cl9 --local list --json
ssh server -- cl9 --local -p 25404251-2375-… agent start
```
- **`--local` also ends the chain**: a machine that is asked answers for its own folders only.
- `cl9` is looked for in `~/.local/bin` too: a command over SSH often has a short PATH.
- Which project (0026): the name or the beginning of the uuid must fit exactly one entry of the registry. A command for a local project does not wait for the network.
- Arguments are quoted once, in one place. Exit code, output and `--json` come back unchanged. SSH's own 255 means "not reached".
- Where a command asks something, it gets a terminal (`ssh -t`). Without one it does not run, as today.
- SSH keeps the connection open between commands (ControlMaster). Measured: 700 ms for a new connection, 115 ms on an open one.
- A `Project` stays a real local folder (0016), and no provider learns about SSH. One module runs cl9 on another machine, and nothing runs it here.
- **Versions may differ.** A command runs completely in the other cl9. Only `list --json` has to be understood on both sides: fields are added, never renamed or removed.

### 5. When a machine is not reached
**Not reached is not missing.** `cl9 list` shows its projects as "not reached", with the time they were last seen. Each machine gets a short time limit. Nothing is removed, repaired
or started elsewhere because of it. If the connection breaks during a command, cl9 says that it does not know whether it was carried out, and does not try again.

### 6. Agents, messages and the schedule
- An agent runs in the terminal manager of its machine and goes on when SSH ends.
- `cl9 -p NAME send TEXT` runs next to the agent, so the check whether it can take the message happens there.
- **Each machine schedules its own projects only.** `all` or a label in `cron.toml` means local projects, and cl9d never sends over SSH. No prompt is delivered twice, and a server's
  schedule runs while the laptop sleeps.
- Logins do not travel. No variables are passed on.
- Messages between agents do not use this: SSH as the operator is far more than the right to write to somebody. They get an ADR of their own.

### 7. Who can reach what
- **SSH decides, and it is all or nothing**: whoever can log in as a machine's operator can do everything cl9 can there. Agents without isolation can use the operator's key.
  This is accepted: we trust them (0021 §6).
- Agent forwarding is off, whatever `~/.ssh/config` says.
- What another machine answers is data: control characters are removed, and nothing in it is run.
- The web UI shows local projects only. Its login (cl9-bhd) comes before it shows others.

### 8. A project has one home; moving it is a command
A project is on one machine. `cl9 migrate location` moves it (0027). It keeps its uuid, and it is gone from the old machine's own projects before its agent starts on the new one, so
that there are never two.

## Considered and rejected
- **One controller with the only list**: see Context.
- **A list of machines instead of projects** (`cl9 remote add`), asked each time: new projects would appear by themselves, but it is a second concept next to the registry, and one
  sees everything or nothing of a machine.
- **`registry add` next to `import`**: one command that takes any location does both.
- **A daemon with an API on each machine**: a second way to log in, versions to keep compatible, one more thing that has to run.
- **Mounting folders of other machines**: git, SQLite and locks suffer, and processes and terminals would still be on the other side.
- **SSH inside the providers**: every provider and every file access would have two ways.
- **Kubernetes, Nomad or similar**: they place replaceable processes. A project is a folder with a history.

## Consequences
+ One concept: a registry of locations. Nothing has to be always on, and no machine is special.
- **A project made on another machine appears here only after `import`.**
- No machine is sure to know every project.
- A name can become ambiguous after an import; then the uuid says which.
- Each machine has its own `cron.toml`, needs cl9d for it, and is updated by itself.
- Machines differ. On NixOS, prebuilt programs do not start without nix-ld, so mise does not work there as it is, and `unix-user` expects `/bin/bash` and `/etc/sudoers.d`.
  `cl9 global doctor` should say what a machine lacks.

## Steps
1. `cl9 registry import`, `cl9 list`, `cl9 -p`, `--local`, `cl9 init LOCATION`, `global doctor` for entries that are gone.
2. `broadcast` across machines.
3. `agent attach`; what `global doctor` checks about the machine. Later the web UI (after cl9-bhd).
