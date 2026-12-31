# ADR 0021: Isolation, and a Unix user per project

**Date**: 2026-12-29
**Status**: Accepted; `unix-user` built 2026-12-29, `nono` too; the inbox not built
**Changed by**: 0027 (`unix-user` is set up by `cl9 migrate isolation unix-user`, not by `doctor --fix --yes`)
**Changes**: ADR 0016 (a new part `Isolation`), 0020 (a sandbox is no harness profile; 0020 is replaced by 0024)
**Also changed by**: 0031 (the node gives the default: `~/.cl9/node.toml`; `[isolation]` in `cl9.toml` is for a project that differs, and `agent start` asks once)
**Related**: issues #48 (secrets), #49 (gopass), #50 (Unix users), #51 (nono)

## Context
Agents run without approval prompts on hosts with many projects. As long as they share a user, "stay in your own project"
is only a rule: each can read the others' files and credentials and type into their terminals.

## Decision

### 1. Isolation is a part of the project, with one provider
```toml
[isolation]
provider = "nono"     # none | nono | unix-user; without it the node's default (ADR 0031), else none
```
Everything that runs project code runs inside it: the agent, its environment (`.envrc`), `[screen] wrap`, `cl9 run`, and the
programs cl9 itself starts in the project's folder, such as git, whose config is code too. When the isolation asked for is
not there, nothing starts. There is no fallback to less.

A provider answers five questions, and nobody asks which provider it is:

| | |
|---|---|
| `argv(command)` | this command, isolated; refuses rather than run it with less |
| `inside()` | does cl9 itself run isolated already? |
| `pending()`, `apply()` | what needs the owner's yes (root commands, changed rules), and doing exactly what was shown |
| `trusts_env()` | may cl9 load the project's `.envrc` for the programs it runs itself? Only without isolation |

**Only `cl9 doctor` changes anything.** A project that is not isolated as its manifest says differs from its target like any other: `doctor`
reports it, `doctor --fix --yes` shows what is pending and asks, in the same way for every provider. `cl9 agent start` starts a process and
nothing else: with the isolation there is, or not at all.

### 2. `unix-user`: the project gets an account and lives in its home (Linux)
- User `cl9-NAME` (the project's name at setup in lower case, other characters as `-`), group `cl9-agents`, folder
  `/home/cl9-NAME/FOLDER` (ADR 0022). Not the home itself: the user's `~/.claude` and the repository's `.claude` must not collide.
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
| User | `cl9-` and the project's name, lower case, every other character as `-`: `HeinrichHartmann.com` is `cl9-heinrichhartmann-com`. At most 32 characters. If that name is taken, the first 4 characters of the uuid are added: `cl9-math-b0a1`. The user is found by the uuid in its comment, so it keeps its name when the project gets another one (ADR 0026) |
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

### 6. `nono`: the same user, writing only in the project
**It prevents accidents, not sabotage.** We trust our agents; they shall not be able to wipe another project by mistake. An agent
that wants out gets out. Where that matters, use `unix-user`.

```toml
[isolation]
provider = "nono"          # the mechanism
preset = "global-read"     # optional: the rules to start from
```
**Mechanism and rules are separate.** `provider` says what isolates. `preset` only chooses the file cl9 writes when there is none;
after that `.cl9/nono.json` alone says what is allowed, so no name in the manifest can be wrong about it. For another preset, delete
the file and run `cl9 doctor --fix`.

The host provides `nono` on PATH, as it does `sudo`: cl9 does not install it, mise neither, and without it nothing starts.

| Preset | `project` (default) | `global-read` |
|---|---|---|
| Writes | the project | the project |
| Reads | the project; tools from the system, Homebrew, Nix, mise; the logins of `gh` | everything, also keys and secrets |
| Systems | macOS, Linux | macOS |

Both start from nono's own profile for Claude Code (`nolabs-ai/claude`) and stay close to it. It also lets programs write in
`~/.claude`, which all projects share, in caches and in temporary folders; we add `~/.npm`, and `~/.dolt` for beads. The network is open.
`~/.ssh` stays closed, so `project` lets git reach GitHub over HTTPS with the login of `gh`, also for remotes given as `git@github.com:`.
Other credential helpers are switched off inside: the one for the macOS keychain waits forever for a keychain that is closed.

- **The rules are a plain nono file in the project**, `.cl9/nono.json`. `cl9 doctor --fix` writes the default once and never touches a
  file somebody has edited. cl9 has no policy language and no commands for it; `nono why` explains a refusal.
- **The agent may edit it.** To get more access it agrees on it with the owner, edits the file and asks for a restart.
  `cl9 doctor --fix --yes` shows the changed lines and asks. What nono gets is the copy last agreed to, `.cl9/isolation.agreed.json`; without a terminal, as after
  a reboot or from another agent, that copy applies. Switching isolation off is such a change too.
- **nono judges the rules, not cl9.** Before a start and in `doctor`, cl9 asks nono for a dry run and passes on what it says: a mistake
  in the file, a missing profile, or rules this system cannot enforce, such as `global-read` on Linux.
- **cl9's own `git` and `bd` calls stay outside**: they are the operator's, and this is not about sabotage.
- **Browser tests** (found with the first real project): Chromium and Firefox talk to their own processes through names they register with
  macOS; both presets allow names beginning with `org.chromium.` and `org.mozilla.`, and nothing else. Older Chromium also crashes without one
  power management interface (`RootDomainUserClient`). Firefox and WebKit bring a sandbox of
  their own, which macOS does not allow inside another. Firefox can do without (`MOZ_DISABLE_CONTENT_SANDBOX`), WebKit cannot: those tests run
  outside, or in CI.
- Servers for MCP that keep files elsewhere in the home are closed in `project`. A project that needs one adds its folder.
- To close a folder in `global-read`, remove `bypass_protection` first: it wins over `deny`. On Linux nono refuses a `deny`
  inside a folder that is open, so there is no `global-read`.

### 7. Isolation says nothing about approval prompts
Isolation limits what an agent can do; whether it asks before doing it is one of the agent's own flags (`args`, ADR 0024). The two are
independent: `doctor` reports and changes neither because of the other. (2.0.0a9 coupled them for a day, by mistake: #63.)

## Considered and rejected
- **Rules for nono outside the project, protected from the agent**: against sabotage, which is not the aim, and the project would no
  longer be complete in its folder.
- **A list of all folders in the home as readable**: unreadable, different on each host, and against nono's own model.
- **A `cl9-admin` account without root**: it could still act as every agent, and each new project would need a second account.
- **A user name in the manifest**: the agent could name another project's.
- **The operator in every project's group, instead of ACLs**: takes effect only at the next login, and depends on each umask.
- **A mapping file of cl9's own**: `/etc/passwd` has the same content and the right owner.
- **A provider for each set of rules (`nono-global-read`)**: one tool under two names, and wrong as soon as the file is edited.

## Consequences
+ The kernel separates the projects; a password store per project (#49) becomes a real boundary.
- An isolated agent cannot use `cl9 list`, `cl9 send` or `cl9 task create --to`: the index and the other projects are out of
  its reach. That needs an inbox (#50). From the operator's side they all work.
- Each user needs its own logins (Claude, GitHub) and its own trust (`direnv allow`). Variables of the operator do not get in.
- The variables in an isolated project's `.envrc` do not reach the programs cl9 runs itself (`bd`, `gh`, `td`), such as a token of its own.

## Open
- The operator's cl9 believes what the project's files say. Known and accepted for now: an agent can name another terminal in
  `.cl9/master.pid`, so that the operator's next `cl9 send` to it is typed there, and a link in `wiki/` or `slides/` shows a file of
  the operator's in the operator's own web UI. The inbox has to end the first, reading as the project's user the second.
- With Herdr, sudo's own terminal has to be switched off for the operator (`Defaults:OPERATOR !use_pty`, see #50). Tested so far
  with tmux and a stand-in for Claude.
- Inbox (#50), gopass (#49), logins for new users, start after a reboot.
- Absolute paths outside of cl9's own files are the owner's to correct after the move.
