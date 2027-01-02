# ADR 0032: The gate (`cl9-gate`): the one door out of the sandbox

**Date**: 2027-01-01
**Status**: Accepted 2027-01-01
**Changes**: ADR 0005 §5 (`cl9 send`, `msg reply`), ADR 0021 (the nono profile cl9 writes)
**Related**: `docs/principles.md` 2, 10, 13; ADR 0006 (status hook), 0031 (node)

## Context
An agent inside nono may write only its own project. That is intended: it must not be able to change other projects. But the
ways agents work together write outside it: `cl9 send` records the message in the target's `.cl9/` and types into its Herdr
terminal, `cl9 task create --to` runs `bd` in the target's folder, `cl9 msg reply` writes into the sender's folder. Inside the
sandbox all three fail, so sandboxed agents cannot collaborate.

Considered and dropped:
- **Write access to all projects**: the sandbox would be gone.
- **The Herdr socket in the sandbox**: it could type into any terminal, and tasks still would not work.
- **An outbox that a daemon delivers**: latency, a process that scans folders, and a daemon someone has to keep running.
- **A socket-activated helper** (launchd, systemd): no daemon, but a second mechanism of our own beside nono.
- **A setuid helper**: what a sandboxed process starts stays sandboxed (Landlock sets no-new-privileges, Seatbelt is inherited),
  and most agents run as the operator anyway.

nono already has the facility: command mediation. Its supervisor, outside the sandbox and alive as long as the agent, runs a
named executable under a sandbox of its own, when the arguments match the profile's rules.

## Decision
1. **`cl9-gate SUBCOMMAND ...`** is the one door out of the sandbox: a second entry point of the cl9 package, same code, same
   installation (nono mediates a command by its name, and once it names `cl9`, every `cl9` goes through the rule; so the gate has
   a name of its own and plain `cl9` stays in the agent's sandbox, tested 2027-01-01 with nono 0.83). Every
   operation an agent may always do but that needs more than its own folder is a subcommand of it. `cl9-gate` alone lists them.
   The first: `send PROJECT TEXT`, `reply ID`, `task PROJECT TITLE`, `list`; later `refresh`.
2. **A gate subcommand is the normal command under a second name.** `cl9-gate send` calls what `cl9 send` calls; the gate is a
   thin click group over the same functions. There is no
   second implementation and no "if sandboxed" in the logic.
3. **What may pass**: an operation on behalf of the calling project, with arguments the command checks itself, that the agent may
   always do. What needs the owner's yes (snapshot drop, export, restore, `--force`) never goes into the gate.
4. **The gate runs unrestricted.** The nono profile cl9 writes for a project (`.cl9/isolation.agreed.json`) mediates `cl9-gate`,
   pinned to a launcher, `$CL9_HOME/bin/cl9-gate`, that execs the installed one (#226: nono pins the inode at the session's start, and every `uv tool install` replaces the installed file; the launcher is rewritten only when its content changes, and `$CL9_HOME/bin` is the one place for such launchers), and grants it all files, the network and the keychain: it is a tool with a clear purpose,
   guarded against accidents by its own small grammar, not by a second sandbox. So the rule does not depend on what is registered or
   on anyone's `PATH`; the gate and what it starts (`bd`, `hc`, `git`) run with the agent's `PATH`. nono 0.83 has no word for
   "unrestricted" and keeps its own state closed: on macOS the grant is `/` (with `allow_parent_of_protected`), on Linux, which cannot
   leave a folder out of a grant, every folder beside the ones on the way to nono's state. `doctor --fix` keeps the rule current.
   Plain `cl9` stays inside the agent's sandbox.
5. **The sender** is the project the agent was started for, written into the profile by cl9; not the working folder.
6. **The test overrides** (`CL9_BD`, `CL9_HC`, `CL9_HOME` and the other `CL9_*` of ADR 0007) must not reach the gate: the agent's
   environment would choose what runs with the broader rights. nono gives a mediated command a minimal environment (`HOME`,
   `PATH`, `USER`, `LANG`, `TERM`, ...), so they do not arrive; the profile adds back only what the operator set cl9 up with. No code
   asks where it runs.
7. **The hint**: cl9 sets `CL9_SANDBOX=nono` when it starts an agent in nono. When a command fails on a permission error and the
   variable is set, cl9's top-level error handler adds: you are in the sandbox, use `cl9-gate ...`. One place; no command checks
   its environment itself. Unset, the agent gets the plain permission error; nothing opens.
8. **Not sandboxed** (isolation none): the normal commands work as today; `cl9-gate` works there too.
9. **Replies are delivered to the sender** and its master is told. Plain `cl9 send` run inside a project records it as the
   sender too, and the instruction typed to the receiver names `cl9-gate reply ID`, which works in and outside the sandbox.

## Consequences
+ Sandboxed agents collaborate: messages, tasks and replies are delivered at once, in the call, with the result as exit code.
+ No daemon, no socket, no outbox of ours: nono's supervisor is the parent that carries it.
+ The exception is visible in the profile and small: one mediated command, one prefix.
- A bug in a gate subcommand runs unrestricted, and the agent's `PATH` chooses the `bd` it starts. Guarded against accidents, not
  sabotage (principle 10).
- Projects with a Unix user of their own run without nono: they need a second route (e.g. a sudo rule for `cl9-gate`). Open.
- Across nodes, the gate forwards over ssh to the node's cl9 (ADR 0025). Open; not in the first step.
- Agent mail, later, is another gate subcommand.
