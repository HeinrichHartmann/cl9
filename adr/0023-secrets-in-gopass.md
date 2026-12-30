# ADR 0023: Secrets in gopass, asked for by the parts

**Date**: 2026-12-29
**Status**: Accepted as a spike; built, except making and renewing credentials
**Changes**: ADR 0022 (Claude comes from the host), 0016 (a new part `Secrets`, a third optional question to every part)
**Related**: issues #48, #49, #60

## Context
Agents need credentials, first of all for GitHub. A project shall have its own, a leaked disk shall reveal none, and one action after a
reboot shall be enough. The aim is to prevent accidents, not to withstand an attacker on the host.

## Decision

### 1. A part declares, the environment provides, the secrets provider keeps
Corrected on 2026-12-30 (#60, #62): the first version let the part say how its token is made and in which variable it goes.

| | Knows | Does not know |
|---|---|---|
| **Part** (`credentials()`) | that it needs `github` for `owner/repository`, as it needs the program `git` | how a token is made, kept or handed over |
| **Environment** (`supply(command)`) | how each kind is provided: made, looked up, which variable it goes in | which part asked |
| **Secrets provider** (`gopass`) | names and values | what they are for |

- `[secrets] provider = "gopass"` (default `none`) keeps entries in a store of the project's own: `.cl9/gopass`, encrypted with age.
- For `github` the environment looks up the entry `github/token` and hands it over as `GH_TOKEN`. `cl9 doctor` names a missing one, with a link that
  makes a fitting token and the command that stores it: `cl9 run -- gopass insert -f github/token`. cl9 has no commands of its own for entries.
- **Not there yet: making credentials.** A GitHub App (#62) gives tokens for one repository that last an hour. The environment will make and renew them; the
  App's own key is an ordinary secret in the store of whoever provisions. A variable set at the start does not fit a token that expires: how a running
  agent gets the renewed one is open.

### 2. Locked until somebody unlocks it
- `cl9 secret unlock [--all]` asks for the passphrase, or reads it from stdin, so it can be sent over SSH from another machine. The first time it makes
  the store. `--all` uses one passphrase for every project of the host: one action after a reboot.
- gopass's own agent keeps the key in memory. cl9 stores no passphrase.
- `cl9 agent start` refuses while the store is locked: an agent without its credentials would only fail later. A missing entry does not stop it.
- An entry can be added while the store is locked.

### 3. How a secret reaches the agent
`cl9 agent start` and `cl9 run` read it as the project's user and set the variable for the command they start. It is on no command line, in no file and in no
output of cl9. A new or changed secret arrives at the next start; an agent can also read it with `gopass show -o`.

### 4. Rights of the GitHub token
Fine-grained, one repository, a year: contents, issues and pull requests read and write, Actions read. No administration, no workflows, no secrets.
GitHub has no interface to make such tokens: a person has to, in the browser. The link fills in everything but the repository.

### 5. Claude is the host's
`claude` and `git` have to be there for all users. cl9 checks and does not install them. cl9 itself is pinned to the operator's version for the project's
users: mise does not take a release younger than a day as the latest.

## Consequences
+ `gh` works for the agent without a login, and only for its own repository.
- The token is in the environment of the agent and of everything it starts.
- An agent can edit its store, and read all of it while it is unlocked.
- After a reboot nothing starts until somebody unlocks.
- The age backend of gopass is marked experimental. Tested with 1.18.3 on macOS and Debian 13, with a reboot on Debian.
