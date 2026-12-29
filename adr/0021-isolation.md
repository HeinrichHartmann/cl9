# ADR 0021: Isolation, and a Unix user per project

**Date**: 2026-12-29
**Status**: Accepted; `unix-user` built 2026-12-29, `nono` and the inbox not built
**Changes**: ADR 0016 (a new part `Isolation`), 0020 (a sandbox is no harness profile)
**Related**: issues #48 (secrets), #49 (gopass), #50 (Unix users), #51 (nono)

## Context
Agents run without approval prompts on hosts with many projects. As long as they share a user, "stay in your own project"
is only a rule: each can read the others' files and credentials and type into their terminals.

## Decision

### 1. Isolation is a part of the project, with one provider
```toml
[isolation]
provider = "unix-user"     # none (default) | unix-user; nono to come (#51)
```
Everything that runs project code runs inside it: the agent, its environment (`.envrc`), `[screen] wrap`, `cl9 run`, and the
programs cl9 itself starts in the project's folder, such as git, whose config is code too. When the isolation asked for is
not there, nothing starts. There is no fallback to less.

### 2. `unix-user`: the project gets an account and lives in its home (Linux)
- User `cl9-NAME` (the project's name in lower case, other characters as `-`), group `cl9-agents`, folder
  `/home/cl9-NAME/project`. Not the home itself: the user's `~/.claude` and the repository's `.claude` must not collide.
- The project's own files are open to the operator and to the project (ACLs), and closed to everyone else.
- **The record is `/etc/passwd`**: the account's comment names the project's uuid, and the folder's owner says where it
  applies. Only root can change either. A project that edits its manifest does not get out, it only stops starting.
- The agent's conversation stays with the operator's user; the project starts a new one.

### 3. `cl9 doctor --fix --yes` sets it up
- `doctor` reports that the project is not isolated. `--fix` alone never moves anything, so that a fix over all projects
  is harmless.
- `--fix --yes` prints every command that needs root and asks once. `--yes` is no answer to that question, and without a
  terminal nothing runs. `sudo cl9 doctor --fix --yes` does not ask.
- Under `sudo`, cl9 becomes the calling user again at once and keeps root for those commands only.
- It can be run again after a failure. It never takes an account or a folder that is not this project's, and does not
  move worktrees, folders inside another repository, or a project whose agent is running.

### 4. Names and groups
| | |
|---|---|
| User | `cl9-` and the project's name, lower case, every other character as `-`: `HeinrichHartmann.com` is `cl9-heinrichhartmann-com`. At most 32 characters |
| Own group | the same name, no other members |
| `cl9-agents` | all project users, and nobody else. It gives access to nothing; it is there for the sudo rule, and later for the inbox |

They are in no other group. Never add root or a person to `cl9-agents`: the rule below would then reach them too.

### 5. The operator
The operator is **the account that runs cl9**: a normal user of the owner's, with sudo. There is no `cl9-admin`. cl9 never asks for
the name; it takes the account it runs as, under `sudo` the one that called it. That account gets the ACLs, has the index, owns
the terminals, and is named in the sudo rule. So one host is always run from the same account.

| Right | For | Password |
|---|---|---|
| root | setting up a project | yes, as the host has it |
| act as the project users | everything else: `start`, `run`, git in the project | no |

**Setup offers the second right as a sudo rule**, among the commands to approve, unless the operator has it already:
`/etc/sudoers.d/cl9-UID` with `OPERATOR ALL=(%cl9-agents) NOPASSWD:SETENV: ALL`, checked with `visudo` before it counts. It reaches
the project users, present and future, and not root. `SETENV` is for the variables that name the agent's terminal.

No agent runs as the operator, also not one that looks after the host: it would reach every project. Project users have no sudo.

The operator's cl9 reads and writes files in a folder the agent controls. It does not write where a link leads out of the project.

## Considered and rejected
- **A `cl9-admin` account without root**: it could still act as every agent, and each new project would need a second account.
- **A user name in the manifest**: the agent could name another project's.
- **The operator in every project's group, instead of ACLs**: takes effect only at the next login, and depends on each umask.
- **A mapping file of cl9's own**: `/etc/passwd` has the same content and the right owner.

## Consequences
+ The kernel separates the projects; a password store per project (#49) becomes a real boundary.
- An isolated agent cannot use `cl9 list`, `cl9 send` or `cl9 task create --to`: the index and the other projects are out of
  its reach. That needs an inbox (#50). From the operator's side they all work.
- Each user needs its own logins (Claude, GitHub) and its own trust (`direnv allow`). Variables of the operator do not get in.
- A project's variables from `.envrc` are not used for the programs cl9 runs as the operator (`gh`, `td`).

## Open
- The operator's cl9 believes what the project's files say. Known and accepted for now: an agent can name another terminal in
  `.cl9/master.pid`, so that the operator's next `cl9 send` to it is typed there, and a link in `wiki/` or `slides/` shows a file of
  the operator's in the operator's own web UI. The inbox has to end the first, reading as the project's user the second.
- With Herdr, sudo's own terminal has to be switched off for the operator (`Defaults:OPERATOR !use_pty`, see #50). Tested so far
  with tmux and a stand-in for Claude.
- Inbox (#50), `nono` (#51), gopass (#49), logins for new users, start after a reboot.
- Absolute paths outside of cl9's own files are the owner's to correct after the move.
