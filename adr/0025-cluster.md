# ADR 0025: Cluster: one controller, and workers that host projects and their agents

**Date**: 2026-12-30
**Status**: Accepted 2026-12-30; nothing built
**Changes**: 0005 (an index entry names its node; numbers are no longer stored), 0016 §4 ("cl9 does not start cl9" gets one exception), 0018 (cl9d also delivers to
agents on workers; the schedule names projects by uuid)
**Builds on**: 0015 and 0016 (unknown is not missing), 0021 (the operator), 0024 (the agent is a conversation)
**Related**: issues #65 (the proposal this follows), #64 (tools per node), #60 (provisioning); cl9-45k (moving projects), cl9-bhd (login for the web UI)

## Context
cl9 sees one machine. Projects are to run on others too, such as a server that stays on when the laptop is closed. Today each machine would have its own
index, its own ids and its own cl9d, and `cl9 list`, `send` and `broadcast` would each show a part.

## The idea
**One cl9 decides, the others carry out.** The controller knows all projects and where each one lives. To act on a project on another machine it runs that machine's own
cl9 there, over SSH. cl9 has no server on a worker, no API and no protocol besides its command line.

| | Controller | Worker |
|---|---|---|
| Is | the machine the owner works from; exactly one | a machine that hosts projects; any number |
| Has | the list of nodes, the index of all projects, the schedule, cl9d and the web UI | cl9, a terminal manager, the projects with their agents, a copy of its own index entries |
| Starts connections | yes, to the workers | never to the controller |

The controller is the owner's laptop, and it hosts projects too, as node `local`: that is the default configuration. **One machine alone is a cluster with one node: no new file, no new step, no SSH.**

## Decision

### 1. Nodes: `~/.cl9/cluster.toml`, on the controller, written by the owner
```toml
[nodes.hetzner]
uuid = "5e0c…"                   # written by `node add`
ssh = "hetzner"                  # a host for ssh: address, user and key are in ~/.ssh/config
cl9 = "/home/ops/.local/bin/cl9" # optional: a command over SSH often has a shorter PATH
```
- The account SSH logs in to is **the operator of that machine** (0021 §5): a normal user with sudo, no special `cl9-admin`.
- `local` is always there and cannot be defined.
- `cl9 node add NAME --ssh HOST` checks the machine, writes the entry, and notes on the worker whose it is. A machine that already belongs to another
  controller is refused.
- **Every machine has a uuid**, made once by its cl9, in `~/.cl9/node.toml`; on a worker the file also names the controller's uuid. The name in `cluster.toml` is only a label and can
  be changed. Before a changing command the uuid is compared, so an address that now leads to another machine does no harm.

### 2. The controller's index is the authority
```toml
[[project]]
uuid = "b0a1…"
node = "5e0c…"                   # the node's uuid; missing: local
path = "/home/cl9-finance/finance"
```
- **cl9 works with uuids only.** The uuid is the identity; node and path are where it is.
- **Numbers are for people, and calculated.** A project's number is its position among the entries of its node, in the order of the file: `7` on the controller itself,
  `hetzner/3` on a worker. cl9 turns it into a uuid as soon as it reads it, and stores or sends it nowhere: not in the index, the manifest, the schedule or cl9d's records.
- New entries go to the end, and removed ones keep their place (0005). So numbers stay as they are and are not used again. Only pruning removed entries would shift them; that is
  rare, and harmless because nothing has kept a number.
- **A worker's `index.toml` is a copy** of the entries for that worker, in the same order, so `3` there is `hetzner/3` here. Its cl9 needs them to work in a project without the controller. When the two
  differ, the controller's counts, and `cl9 node doctor` reports it.
- On a worker, `cl9 init` and registering refuse and name the way: `cl9 init --node hetzner PATH` on the controller. Everything else works there as usual.
- Projects a machine had before it became a worker are taken in with `cl9 node import NAME`, by uuid and in their order, so they keep their numbers. The
  command shows the list and asks. A uuid that is already registered elsewhere is reported and not taken in; a removed entry does not count, it is what a project leaves behind
  that has moved.

### 3. Remote is decided once, at the command
A `Project` stays what it is: a real local folder (0016). No provider learns about SSH.

Commands are functions of a project, registered for one project and for `broadcast` (0005 §4). That is where the paths part: for a project on `local` the function is called,
for another one the same command runs on its node:

```
ssh hetzner -- /home/ops/.local/bin/cl9 at b0a1… agent start
```
- **`cl9 at UUID CMD`** finds the folder in the worker's index and compares the uuid in the manifest before it does anything. A path alone could by now be another project.
- Arguments are quoted once, in one place. Exit code, output and `--json` come back unchanged. SSH's own 255 means "not reached".
- Where a command asks for something, such as `doctor --fix --yes` for root (0021 §3), it gets a terminal (`ssh -t`) and asks the owner. Without one it does not run, as today.
- This is the exception to "cl9 does not start cl9": **only on another machine**, and only in `providers/ssh.py`.

| Command | In a cluster |
|---|---|
| `cl9 list`, `broadcast …` | all projects of all nodes; the nodes are asked at the same time, each once |
| `cl9 broadcast 7 agent start`, `… hetzner/3 send TEXT` | the way to a single project, from anywhere on the controller; as today |
| `cl9 node list / add / import / remove` | the nodes. `remove` refuses while projects are registered there |
| `cl9 node doctor` | reached? same cl9 version? what the host has to provide (0022 §4)? are the index entries the same? Installing is #64 |

**All nodes run the same cl9 version.** With another version on a worker only reading commands run there, and `node doctor` names the command that updates it.

### 4. Agents on a worker
The agent runs in the worker's own terminal manager, as the user its isolation asks for, in the environment its project declares. It is an ordinary project agent (0024);
nothing in the project says that it is on a worker.

- **The session belongs to the worker, not to the connection.** It goes on when SSH ends and when the controller sleeps. `node doctor` checks that the host does not end a user's
  processes at logout (systemd: lingering).
- Its conversation, `state.json` and `master.pid` are on the worker. Whether it runs is asked there, never concluded from a process number on the controller.
- `cl9 agent attach` shows the agent's terminal, on whichever node it is (`ssh -t`, then the terminal manager's own command).
- **Logins do not travel.** Claude and GitHub have to be logged in on the worker. The controller's variables are not passed on; credentials come from the project's
  store there (0023), which can be unlocked over SSH.
- After a worker has restarted, `cl9 broadcast agent start` brings its agents back, as on one machine.

### 5. Messages and the schedule
- `cl9 send` runs on the worker, so the check whether the agent can take it happens next to the agent. Replies stay in the project and are collected with
  `cl9 broadcast msg show ID`.
- There is one cl9d, on the controller. The rules of 0018 stay: wait up to 3 hours, deliver at most once.
- **A broken connection leaves open whether the message arrived.** The worker notes a message id before it types and refuses one it has already, so the same id can safely be
  sent again. cl9d therefore tries again within the 3 hours instead of reporting it as uncertain.
- Agents cannot write to agents on other nodes yet, as isolated ones cannot on one machine (0021). That is for the inbox (#50) or a mail service, in an ADR of its own.

### 6. When a node is not reached
**Not reached is not missing.** Its projects stay in the index, and are shown as "not reached" with the time they were last seen. Nothing is tombstoned, repaired or started
elsewhere because of it.

| Off | Goes on | Waits |
|---|---|---|
| Controller | all agents on workers, and `cl9` in their projects | overview, schedule, messages, new projects |
| Worker | everything else | its projects; `broadcast` reports them as "not reached" and goes on with the other nodes |

No project moves by itself. The index names one node per project, so a project has one home in the cluster. Moving is a command of its own (cl9-45k); for that, the index can
take the place of the lock planned there.

### 7. Who can reach what
- **Whoever can use the controller's SSH key is operator on every worker.** Agents on the controller without isolation, or with nono's `global-read`, run as the owner's user and
  can read that key. This is accepted: agents on the controller are the normal case, we trust them (0021 §6), and cl9 does not warn about it.
- A worker gets no key and no login for the controller or for other workers. Agent forwarding is off (`ForwardAgent=no`), whatever `~/.ssh/config` says.
- **What a worker sends back is data.** Whoever controls it can invent output, so control characters are removed before it reaches the terminal, and nothing in it is run. The
  damage of a taken-over worker ends at that worker and the credentials on it.
- **The `parent` in a manifest gives no rights.** The agent can edit it. If reporting lines are to decide who may write to whom, they belong in a file of the owner's on the
  controller; that comes with the ADR on messages between agents.
- The web UI would show the projects of all nodes to whoever reaches it. Its login (cl9-bhd) comes before it shows workers.

## Considered and rejected
- **A daemon with an API on each worker**: a second way to log in, versions to keep compatible, one more thing that has to run. SSH has solved access already.
- **Independent machines, and an overview that collects from all**: no single point, but nobody can say where a project belongs when two claim it.
- **Mounting the workers' folders on the controller**: git, SQLite and locks suffer, and processes and terminals would still be on the other side.
- **SSH inside the providers**, each running its tool remotely: every provider and every file access would have two ways. One command per project is a much narrower gap.
- **Kubernetes, Nomad or similar**: they place replaceable processes. A project is a folder with a history, and has one home.
- **Stored numbers for the whole cluster**: one place has to give them out, and taking in a machine renumbers its projects.
- **Numbers from the sorted uuids**: also calculated, but a new project lands anywhere in the list and shifts the others.
- **A second controller for failover**: needs consensus. Agents go on without the controller; a backup of `~/.cl9` is enough.

## Consequences
+ All projects in one list, and the same commands wherever they are.
+ Agents keep working when the laptop is closed.
+ Hardly any new machinery: a list of nodes, one field in the index, one way to run a command.
- The schedule stops while the laptop sleeps, as today. Agents on workers go on.
- The controller's index matters more now and needs a backup.
- `cl9 list` waits for the network: a short time limit per node, then "not reached".
- cl9 has to be updated on all nodes together.

## Steps
Each its own pull request, usable by itself:
0. Numbers are calculated, `id` and `next_id` go away (standard 5). No cluster needed.
1. `cluster.toml`, `node` in the index, `cl9 node add / list / doctor`, `cl9 at`.
2. `cl9 list` and `broadcast` across nodes; `init --node`; `node import`.
3. `agent attach`, cl9d's delivery to workers.
4. The web UI across nodes, after cl9-bhd.

## Open
- A catalogue of shared services, such as Agent Mail, in `cluster.toml` (#65): left out until the first one is used.
