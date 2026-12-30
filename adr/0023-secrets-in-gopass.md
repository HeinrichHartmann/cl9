# ADR 0023: Secrets in gopass, asked for by the parts

**Date**: 2026-12-29
**Status**: Accepted; built, except making and renewing credentials, and the owner's key (section 2, #74)
**Changes**: ADR 0022 (Claude comes from the host), 0016 (a new part `Secrets`, a third optional question to every part)
**Related**: issues #48, #49, #60, #74; ADR 0028 (backup)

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

### 2. Locked until the owner unlocks it
Changed on 2026-12-30 (#74): the owner can open every store with one key. Before, each store had a passphrase somebody had to choose and keep.

- **The owner's public keys** are in `~/.cl9/owner-keys` on every machine, one on a line: `age1…`, or an SSH public key. Two are recommended: one for every day, and a spare that is
  kept offline. A private key is never on a machine that only runs projects.
- **`cl9 secret init`** makes the store, with a random password that nobody sees. The password is encrypted for the owner's keys with `age` into `.cl9/unlock.age`, together with the
  project's uuid. It fails when there is a store already, or no key of the owner's. No other command makes a store.
- **`cl9 secret unlock [--all]`** runs where the owner's private key is, also with `-p` for a project on another machine: that one sends `unlock.age`, it is decrypted here, and only the
  password goes back, over SSH and on stdin. `--all` does so for every project of the registry: one action after a reboot. The private key is read from `~/.cl9/owner-key`,
  or from the file given with `-i`. A password on stdin is accepted as well.
- **It opens only what was asked for**: the uuid in `unlock.age` has to be the one in the registry here. Otherwise a machine that was broken into could have the password of another
  project decrypted.
- gopass's own agent keeps the opened key in memory until a reboot or `cl9 secret lock`. cl9 stores no password in the clear.
- **`cl9 secret rewrap`** encrypts the password anew for the keys in `owner-keys`, after these have changed. For a store without `unlock.age` it asks for the passphrase once.
  It does not take back what an old key could open: for that, the secrets themselves have to be replaced.
- `cl9 agent start` refuses while the store is locked: an agent without its credentials would only fail later. A missing entry does not stop it.
- An entry can be added while the store is locked.
- `cl9 doctor`: error without a store or `unlock.age`; warning when it is locked, or when only one key of the owner's is known.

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
- After a reboot nothing starts until the owner unlocks.
+ With the owner's private key and a copy of `.cl9/gopass` and `.cl9/unlock.age`, all secrets of a project can be recovered. Tried on 2026-12-30 with gopass 1.18.3 and age 1.4.0.
- **The owner's private key opens everything**, and if all of the owner's keys are lost, nothing can be recovered.
- The age backend of gopass is marked experimental. Tested with 1.18.3 on macOS and Debian 13, with a reboot on Debian.

## Considered and rejected
- **git-crypt**: while it is unlocked, the secrets are readable files in the project's folder. It needs GPG keys and a git repository. The idea is kept: encrypted for the owner, by a public key.
- **The owner as a second reader of every entry in gopass**: works too, but every entry has to be encrypted for both, also those an agent adds. One small file does the same.
- **Sending the store to the owner and the opened secrets back**: more secrets travel than needed.
- **An SSH agent or a hardware key**: `age` needs the private key itself, as a file.
