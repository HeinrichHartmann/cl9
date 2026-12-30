# ADR 0023: Secrets in gopass, asked for by the parts

**Date**: 2026-12-29
**Status**: Accepted; built, except making and renewing credentials, and the trusted machines (section 2, #74)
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

### 2. Locked until a machine the owner trusts unlocks it
Changed on 2026-12-30 (#74): the owner can open every store, with nothing to invent or to remember. Before, each store had a passphrase somebody had to choose and keep.

- **A private key belongs to a machine and never leaves it**, as with SSH. The owner trusts machines, for example a laptop, and every trusted machine can open every store. A machine that only runs
  projects is not trusted: whoever breaks into it would have the secrets of all projects everywhere.
- **`cl9 secret trust`** on a machine makes its key, `~/.cl9/machine-key`, the first time, and prints the public one. **`cl9 secret trust KEY NAME`** adds the public key of another
  machine. The list is `~/.cl9/trusted-keys`, on trusted machines only: `age1…` and a name on each line.
- **One entry should be a recovery key** that is on no machine: made with `cl9 secret trust --recovery`, shown once, to be printed or kept in a password manager. It is needed only when
  all trusted machines are lost, and it is the only step by hand.
- **`cl9 secret init`** makes a project's store with a random password that nobody sees. The password is encrypted with `age` for all trusted keys into `.cl9/unlock.age`, together with the
  project's uuid. It fails when there is a store already. No other command makes a store.
- **`cl9 secret unlock [--all]`**: `unlock.age` is decrypted with the machine's key, and the password opens the store. `--all` does so for every project of the registry: one action
  after a reboot. A password on stdin is accepted as well.
- **All of these run on the trusted machine**, also with `-p` for a project on another one: that one sends `unlock.age`, or gets the public keys, and only the project's own password goes there,
  over SSH and on stdin.
- **It opens only what was asked for**: the uuid in `unlock.age` has to be the one in the registry here. Otherwise a machine that was broken into could have the password of another
  project decrypted.
- **`cl9 secret rewrap [--all]`** encrypts the passwords anew for the keys trusted now, after a machine was added or removed. For a store without `unlock.age` it asks for the passphrase once.
  Copies of the old file can still be opened with a removed key: when a machine was stolen, the secrets themselves have to be replaced.
- gopass's own agent keeps the opened key in memory until a reboot or `cl9 secret lock`. cl9 stores no password in the clear.
- `cl9 agent start` refuses while the store is locked: an agent without its credentials would only fail later. A missing entry does not stop it.
- An entry can be added while the store is locked.
- `cl9 doctor`: error without a store or `unlock.age`; warning when it is locked, when only one key can open it, or, on a trusted machine, when it is encrypted for other keys than those trusted now.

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
- After a reboot nothing starts until a trusted machine unlocks.
+ With the key of a trusted machine and a copy of `.cl9/gopass` and `.cl9/unlock.age`, all secrets of a project can be recovered. Tried on 2026-12-30 with gopass 1.18.3 and age 1.4.0.
- **A trusted machine can open everything.** If all of them and the recovery key are lost, nothing can be recovered.
- The age backend of gopass is marked experimental. Tested with 1.18.3 on macOS and Debian 13, with a reboot on Debian.

## Considered and rejected
- **git-crypt**: while it is unlocked, the secrets are readable files in the project's folder. It needs GPG keys and a git repository. The idea is kept: encrypted for the owner, by a public key.
- **The owner as a second reader of every entry in gopass**: works too, but every entry has to be encrypted for both, also those an agent adds. One small file does the same.
- **Sending the store to the owner and the opened secrets back**: more secrets travel than needed.
- **One private key of the owner's, copied to every machine**: it would have to travel, and one stolen machine would mean a new key everywhere.
- **The machine's SSH key**: `age` can use one, but not through an SSH agent or from a hardware key. A key of its own can be made and replaced without touching SSH.
