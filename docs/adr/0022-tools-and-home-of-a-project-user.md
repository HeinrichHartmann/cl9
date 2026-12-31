# ADR 0022: Tools from mise, and a home that works

**Date**: 2026-12-29
**Status**: Accepted as a spike; built for `unix-user`. The wider design is open (issue #60)
**Changed by**: 0027 (`cl9 migrate` creates the user and moves the project; `doctor` repairs the home)
**Changes**: ADR 0021 (the folder's name, what setup does), 0016 (mise as an environment provider; two optional questions to every part)
**Related**: issues #58, #59, #60

## Context
A project moved to a Unix user of its own could not work: no tools on the PATH, no Claude, questions at its first start, no key for the
repository. Each step was done by hand on the first host (#59).

## Decision

### 1. Parts say what they need, others supply it
- `needs()`: programs, by name. The agent needs `claude` and `cl9`, tasks need `bd` or `gh`. No part knows where they come from.
- `home(home)`: what is missing in the home of the project's user for this part. Claude: its first-run answers, trust in the project's
  folder, cl9's skill, the agent's notes about the project. Git: the name for commits, and the one key `core.sshCommand` names.
Both have an empty default.

### 2. `[environment] provider = "mise"`
It is the default with `unix-user`, else `direnv` stays. mise runs everything (`mise exec`), and only its provider knows which mise tool has
which program. What the parts need is declared in the user's own mise file, `~/.config/mise/conf.d/cl9.toml`; the repository's files
are not changed. Tools the host installed for all users are used, the others are installed for this user.

### 3. Who does what
| | |
|---|---|
| `cl9 doctor --fix --yes` | creates the user, moves the project, fills the home. Shows every step and asks. Installs no tools |
| `cl9 agent start`, `cl9 run` | install what is declared and missing, check that each needed program is there, then start. Else they fail |

Files that exist are merged or left alone, never replaced. cl9 answers Claude's question whether to trust the folder only here: for the
project's own folder, and after the owner has seen it in the list.

### 4. What the host has to provide
git, Claude Code for all users (ADR 0023), sudo, `acl`, mise, a screen manager (Herdr or tmux) and cl9 for the operator. With Herdr also `Defaults:OPERATOR !use_pty` for
sudo, or Herdr does not recognise the agents. mise has no git. Whatever mise cannot supply cleanly is
documented as a need of the host and left to its provisioning.
The host also provides `nono` for projects that use it: it never comes from mise, and without it on PATH nothing starts.

### 5. The login of Claude may live in memory only
cl9 passes `CLAUDE_CODE_OAUTH_TOKEN` on by name from the terminal it starts the agent in. It stores nothing.

### 6. The folder keeps its name
`/home/cl9-NAME/FOLDER`, not `/home/cl9-NAME/project`: screen managers show the folder's name. A project from before moves once more.

### 7. A temporary folder of its own
`TMPDIR` is `~/.cache/tmp`. Programs that use a fixed name in `/tmp` failed as soon as another user had made it: seen with a test loader and a
browser profile.

## Consequences
+ One command and one start, on a host that has the few things above.
- The first start takes as long as the downloads.

## Open
- GitHub: solved in ADR 0023. cl9 never copies the operator's login.
- Things a project keeps outside its folder, such as a toolkit in the operator's home.
- `.beads` is open to the operator through ACLs, and beads warns about it.
- Task lists in beads exist only in the user's home. An export for the host's backup, whatever the task provider, was asked for.
- Command lines of other users are visible in the process list unless the host hides them (`hidepid`).
- mise for projects that share the operator's user, and Nix (#60).
