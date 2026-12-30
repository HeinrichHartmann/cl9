# ADR 0023: Secrets in gopass, asked for by the parts

**Date**: 2026-12-29
**Status**: Accepted; built, except making and renewing credentials, and the key pairs (section 2, #74)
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

### 2. Two key pairs: the owner's and the project's
Changed on 2026-12-30 (#74). Before, each store had a passphrase somebody had to choose and keep.

| | Private key | Public key | Opens |
|---|---|---|---|
| **Owner** | on the owner's own machines, and as a recovery code in a password manager or on paper; never on a machine that only runs projects | with every project: `.cl9/owner.pub` | everything, also when the project's machine is gone |
| **Project** | the entry `project/key` in its store: there only while the store is unlocked | `.cl9/project.pub` | what is encrypted for this project |

What several may read is encrypted once, with `age`, for the public key of each. A project's key travels with its store.

**The owner's machines**
- `cl9 owner init` makes the owner's key and shows the recovery code once.
- A new laptop: `cl9 owner join` there makes a key of that machine, which never leaves it, and prints its public part. `cl9 owner admit KEY` on an old laptop prints the owner's key,
  encrypted for the new one, to be pasted there. Without an old laptop, the recovery code is typed in.
- A machine that only runs projects gets the owner's **public** key once: `cl9 owner set KEY` writes `~/.cl9/owner.pub`, and every project made there takes it over.
- **No project and no backup changes for a new laptop**: they know the owner's key only.
- When a laptop is stolen: a new owner's key, `cl9 secret rewrap --all`, and new secrets, since old copies can still be opened with the old key.

**The project's store**
- **Every new project gets its store and key pair from `cl9 init`**, when gopass and `age` are there and the machine knows the owner's public key. It needs no input from the owner, and the store
  is open afterwards. Otherwise the project is made without, and `cl9 doctor` says what is missing. For a project that is there already: `cl9 secret init`.
- `cl9 secret init` makes the store with a random password that nobody sees, encrypted for the owner into `.cl9/unlock.age` together with the project's uuid, and the project's key pair.
  It fails when there is a store already. No other command makes a store.
- `cl9 secret unlock [--all]` runs on a machine of the owner's, also with `-p` for a project on another one: that one sends `unlock.age`, and only the project's own password goes back,
  over SSH and on stdin. `--all` does so for every project of the registry: one action after a reboot. A password on stdin is accepted as well.
- **It opens only what was asked for**: the uuid in `unlock.age` has to be the one in the registry here. Otherwise a machine that was broken into could have the password of another
  project decrypted. It also warns when the project's `owner.pub` is not the owner's.
- `cl9 secret rewrap [--all]` encrypts anew after the owner's key has changed. For a store without `unlock.age` it asks for the passphrase once, and makes the project's key pair.
- gopass's own agent keeps the opened key in memory until a reboot or `cl9 secret lock`. cl9 stores no password in the clear.
- `cl9 agent start` refuses while the store is locked: an agent without its credentials would only fail later. A missing entry does not stop it.
- An entry can be added while the store is locked.
- `cl9 doctor`: error without a store, `unlock.age` or key pair; warning when it is locked.

**What this does not protect**: whoever can log in as a machine's operator reads the files of its projects, and their secrets while they are unlocked.

**Public keys are found through the registry**
- Whenever cl9 reads a project for the registry (`registry import`, `refresh`, any other contact), it takes note of its public key, in `~/.cl9/state/keys.json`: uuid, name, key. So a project
  can be named instead of its key. Each machine finds out for itself; nothing is synchronized (ADR 0025).
- **The first key seen stays.** When a project shows another one later, cl9 warns and goes on using the first until somebody confirms the new one, as SSH does with a server. Otherwise a machine
  that was broken into could put its own key in the place of another.
- The owner's key is never taken from a scan, only from `cl9 owner set`.
- `cl9 trust PROJECT|KEY` lets another project read what this one encrypts, first of all its backups, from the next run on. `cl9 trust` alone lists who can. The owner always can. Adding a reader
  asks for a yes on the terminal: an agent does not decide it.

**Later**: signed messages between projects. `age` encrypts and does not sign, so signing needs a second key.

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
+ With the owner's key and a copy of `.cl9/gopass` and `.cl9/unlock.age`, all secrets of a project can be recovered. Tried on 2026-12-30 with gopass 1.18.3 and age 1.4.0.
- **The owner's key opens everything.** If all the owner's machines and the recovery code are lost, nothing can be recovered.
- The age backend of gopass is marked experimental. Tested with 1.18.3 on macOS and Debian 13, with a reboot on Debian.

## Considered and rejected
- **git-crypt**: while it is unlocked, the secrets are readable files in the project's folder. It needs GPG keys and a git repository. The idea is kept: encrypted for the owner, by a public key.
- **The owner as a second reader of every entry in gopass**: works too, but every entry has to be encrypted for both, also those an agent adds. One small file does the same.
- **Sending the store to the owner and the opened secrets back**: more secrets travel than needed.
- **Encrypting for every laptop's own key**: a new laptop would mean a change in every project and every backup, and a machine that is switched off would be missed.
- **The machine's SSH key**: `age` can use one, but not through an SSH agent or from a hardware key. A key of its own can be made and replaced without touching SSH.
