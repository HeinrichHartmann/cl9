# ADR 0025: One registry of locations: projects here and on other machines

**Date**: 2026-12-30, rewritten twice the same day
**Status**: Accepted; being built: `openspec/changes/add-registry`. Changed by ADR 0031: §2 and §9 (`cl9 migrate location` is gone, a move is `export` and `import`), §2 and §3 (§7 there: entries keep observations, the state is read from them, `retire` and `forget` exist, only `init` and `import` register, nothing removes an entry by itself)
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

**Registries are never synchronized.** A registry changes only by a command on its own machine. cl9 looks into another machine's registry in one case: when the owner says
`cl9 registry import ssh://server`. Everything else goes to the location that is written here.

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
| `cl9 registry list` | what the registry holds: name, uuid, location, last seen. Asks nobody |
| `cl9 registry refresh` | goes to every project: is the machine reached, is the project at its location, can its folder be listed? Then updates "last seen" |
| `cl9 init LOCATION` | makes a project there and adds it. On another machine its own cl9 makes it, and registers it there too |
| `cl9 list` | the projects of the registry, with what each agent is doing now. A column says the machine as soon as there is another one |
| `cl9 -p NAME CMD` | runs a command for one project, wherever it is |
| `cl9 --local …` | only this machine |
| `cl9 migrate location LOCATION` | moves a project (0027), and changes the registries |

**`import` takes one or more locations:**

| Location | Adds |
|---|---|
| a project's folder | that project |
| a pattern, `~/Projects/*` or `'ssh://server/~/Projects/*'` | every project it fits; other folders are passed over |
| `ssh://server` | all projects in that machine's own registry |

It shows what it found and asks; projects that are known already are not asked about, unless they are at another location now: then it offers to change that. It changes nothing in the projects or on the other machine. A pattern for another machine is
quoted, or some shells refuse it; one for this machine may be expanded by the shell, which is why several locations are allowed.

**`refresh` changes nothing but "last seen".** It names each project it could not get to and why (machine not reached, no cl9 there, nothing at the location, another project there,
folder cannot be read), and exits 1 if there is one.

**There is no command to remove an entry.** It goes when the project is gone: `cl9 global doctor --fix --yes`, which looks at the location first.

### 3. What the registry holds
```toml
[[project]]                      # here, as before
uuid = "b0a1…"
path = "/home/me/Projects/math"

[[remote]]                       # there
uuid = "2540…"
location = "ssh://server/home/me/planets"
```
**The uuid says which project, the location only where to look.** The two kinds are apart in the file, so that nothing takes a path on another machine for one here. Before a command the
other cl9 checks that the project at that location has the uuid. If not, nothing runs, and cl9 says so: the project was moved, and `cl9 registry import` tells the registry where to.

**"Last seen" is updated at every contact**, whichever command makes it, for projects here too. It is kept with the name in `~/.cl9/state/seen.json`, apart from the index: it is written
often. Without the file the names of projects elsewhere are unknown until the next `cl9 list`; nothing else is lost.

**The same uuid in two places is an error.** cl9 shows both and picks none.

### 4. Asking and acting
Both are the other machine's own cl9, over SSH:
```
ssh server -- cl9 --local _look /home/me/planets … --json          # who is there, and what is the agent doing?
ssh server -- cl9 --local _at /home/me/planets 25404251-2375-… agent start
```
- Both name the location. The project need not be in the other machine's registry.
- **`--local` also ends the chain**: a machine that is asked answers for its own folders only.
- `cl9` is looked for in `~/.local/bin` too: a command over SSH often has a short PATH.
- Which project (0026): the name or the beginning of the uuid must fit exactly one entry of the registry. A command for a local project does not wait for the network.
- Arguments are quoted once, in one place. Exit code, output and `--json` come back unchanged. SSH's own 255 means "not reached".
- Where a command asks something, it gets a terminal (`ssh -t`). Without one it does not run, as today.
- SSH keeps the connection open between commands (ControlMaster). Measured: 700 ms for a new connection, 115 ms on an open one.
- A `Project` stays a real local folder (0016), and no provider learns about SSH. One module runs cl9 on another machine, and nothing runs it here.
- **Versions may differ.** A command runs completely in the other cl9. Only the answer of `_look` has to be understood on both sides: fields are added, never renamed or removed.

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
- **The web UI has no login: the network protects it.** Whoever reaches its address can read all projects of the registry, other users of the machine too. The owner accepts that (2026-12-30)
  and lists only addresses in a private network (ADR 0018 §5). What must not happen is that somebody gets to run something through it: see §8.

### 8. The web UI
`cl9 global ui` and cl9d show the whole registry. The selector says which machine a project is on, and which are not reached.

**The other cl9 reads, this one shows.** When a project elsewhere is opened, one command runs there, `cl9 --local _watch PATH UUID`. It sends tasks, wiki and slides, then every change, as
lines of JSON over the SSH connection, and answers when the browser wants a comment or an image. It ends when nobody looks any more. Nothing listens on the other machine, no port is
forwarded, and nothing is stored here.

**Reading must never become running.** The UI only reads. Machine, path and uuid of a command come from the registry here, never from the browser, which only picks a project by its uuid.
What the browser asks for within a project goes as data over stdin, never into a command line. Anything that writes, comments to an agent too, needs a login first (cl9-bhd): a prompt to
an agent is a way to run commands.

### 9. A project has one home; moving it is a command
A project is on one machine. `cl9 migrate location` moves it (0027). It keeps its uuid, and it is gone from the old machine's own projects before its agent starts on the new one, so
that there are never two.

### 10. `cl9 broadcast` reaches every node
`-p` is for one project, `broadcast` for several. A *node* is a machine with cl9.

- **Targets are the projects of the whole registry**, wherever they are; `--local` limits it to this node. On another node it does what `cl9 -p PROJECT` does there, so a broadcast never sets off another one.
- **Selected by attributes**: `-l KEY=VALUE` knows `type`, `status`, the project's own `[labels]`, and **`node`**, which a project cannot set itself: the server's name as in its location, for this node the short host
  name. Several `-l` have to match all; `-p A,B,C` names projects.
- **A changing command** first shows all targets with their node and asks once (`--yes` skips that). Every node is contacted before: if one is not reached, or a project is gone, nothing runs. With `--keep-going` it
  runs on the others and names what was left out.
- **A reading command** goes on without a node that is not reached, and says so.
- What needs a person at a terminal stays so (ADR 0021).
- `secrets set` and `secrets list` work under broadcast (ADR 0029): the value is asked for once and goes to other nodes by stdin only.
- `cl9 -p A -p B` and `cl9 -p A,B` are errors that point to `broadcast`.
- The schedule (`cl9 cron`) stays with the projects of its node.

## Considered and rejected
- **One controller with the only list**: see Context.
- **A list of machines instead of projects** (`cl9 remote add`), asked each time: new projects would appear by themselves, but it is a second concept next to the registry, and one
  sees everything or nothing of a machine.
- **Synchronizing registries**, also in small ways, such as correcting a location from the other machine's registry or pointing out projects that are only there: then two registries
  have a say in one, and the question who is right is back.
- **`registry add` next to `import`**: one command that takes any location does both.
- **A daemon with an API on each machine**: a second way to log in, versions to keep compatible, one more thing that has to run.
- **For the web UI, a server on each machine and forwarded ports**: other users of either machine could reach the port.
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
1. `cl9 registry import / list / refresh`, `cl9 list`, `cl9 -p`, `--local`, `cl9 init LOCATION`, `global doctor` for entries that are gone.
2. `broadcast` across nodes (section 10, #85).
3. `cl9 global ui` across machines: `openspec/changes/add-ui-registry`.
4. `agent attach`; what `global doctor` checks about the machine.
