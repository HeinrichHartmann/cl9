# ADR 0029: The disk is trusted; secrets are files

**Date**: 2026-12-30
**Status**: Accepted; not built (#74, #83)
**Changes**: replaces section 2 of ADR 0023 and its gopass store; ADR 0016 (the part `Secrets` has the providers `none` and `envdir`), 0021 (what a sandbox may read)
**Related**: issues #82 (the whole design), #74 (secrets), #83 (check of the disk), #81 (backup); ADR 0021 (Unix users)

## Context
ADR 0023 kept secrets in gopass so that a leaked disk shows none. But the project's files, tickets and conversations lie next to it unencrypted, and they are as sensitive. gopass also has to be
installed before a project is complete, and every store has to be unlocked after a reboot.

## Decision

### 1. Each layer has one job
| Threat | Protected by |
|---|---|
| The machine is off: stolen or discarded disk, a copy of it at the hoster | **disk encryption**, set up on the machine, not by cl9 |
| Another project on the running machine | **Unix users and file permissions** (ADR 0021) |
| Whoever can read the backup | **encryption by restic**, with a password the owner keeps (ADR 0028) |

cl9 relies on the disk and does not encrypt on it once more. After a reboot the owner unlocks the disk once, and that covers everything.

**What none of this protects**: a running machine somebody has broken into, and what an agent itself sends out.

### 2. `cl9 doctor` checks the disk
- It warns when the folder of a project, cl9's own folder or the swap is not on an encrypted device. On Linux it looks for a `crypt` device below the file system, on macOS it asks FileVault.
  Neither needs root. If it cannot tell, it says so.
- A warning, not an error: the project works without, and the owner decides which machine needs it.

### 3. One file for each secret: `provider = "envdir"`
```
secrets/GH_TOKEN
secrets/OPENAI_API_KEY
```
- The folder is `./secrets` in the project, in the open like everything else a project works with.

| `[secrets] provider` | |
|---|---|
| `envdir` (default for new projects) | `cl9 init` and `cl9 doctor --fix` make `./secrets` |
| `none` | no folder; `cl9 secrets` refuses, and nothing is set for the agent. Projects that have it keep it |

- **git never takes it**: `secrets/.gitignore` with the single line `*` ignores the folder and itself, as virtual environments do. The project's own `.gitignore` stays as it is.
- A folder `secrets` that cl9 did not make and that has files in it is left alone; `cl9 doctor` reports it.
- `Secrets` stays an interface, so that another provider can come later.
- **The file's name is the variable, its content the value**, as in Kubernetes, Docker (`/run/secrets/NAME`) and `envdir`. No format, no parser, values with several lines work.
- `cl9 agent start` and `cl9 run` set all of them for the command they start; one line end at the end of a file is left out. A file whose name cannot be a variable, such as `server.pem`, is not
  set; programs read it themselves. A new value arrives at the next start.
- **The Unix user is the identity**, as with SSH keys: files 0600, the folder 0700, owned by the user the project runs as. No daemon, no login, no further key.
- `cl9 secrets set NAME` reads the value from the terminal without showing it, or from stdin; `cl9 secrets get NAME` prints it; `cl9 secrets list` shows the names. They are only helpers: writing the file is as good.
  All work with `-p`, also for a project on another machine; the value goes over SSH on stdin, never on a command line.
- **Several projects at once**: `cl9 -p A,B,C secrets set NAME` asks once and stores the value in each, also on other machines. First all projects are looked up, and nothing is stored when one is unknown or keeps no
  secrets. Then each is reported; one that fails does not stop the others, and the command can be repeated.
- `cl9 secrets set NAME=VALUE` works too. Then the value is in the shell's history and, for a moment, in the list of processes, so asking is the better way. cl9 itself passes it on by stdin only.
- `cl9 doctor`: an error when others can read a secret, or when git tracks one; `--fix` corrects the permissions. A credential a part needs and nobody has given is named, as before (ADR 0023 §1):
  for GitHub that is `GH_TOKEN`.
- They move with the project (ADR 0027). **They are not in the backup** (ADR 0028): a secret is an access card, and one gets a new one. What cannot be issued again is content and belongs to the
  project's files.
- The provider `gopass`, `cl9 secret unlock` and `lock` go away. Nothing is converted; `cl9 doctor` reports a manifest that still names it.

## Consequences
+ `cl9 init` is complete at once, with no program to install first.
+ After a reboot an agent can start as soon as the disk is open.
+ One action after a reboot, for everything on the machine.
- **On a machine without disk encryption, secrets are in the clear on the disk.** Before, those in gopass were not. `cl9 doctor` says so.
- An agent, and everything it starts, can read all secrets of its project at any time. The better way for a service is a credential that expires; for GitHub that is #62.

## Considered and rejected
- **gopass for each project** (ADR 0023): protects only the secrets, not the files next to them.
- **A key pair for each project and one for the owner**, public keys found through the registry, `cl9 trust`: were only needed to get the password of a backup out of a project that is gone. Now the owner
  puts the password in as a secret and so has it already (ADR 0028).
- **Secrets encrypted on disk, with the key next to them**: protects nothing.
- **One `.env` file**: usual for web projects, which often have one of their own already; the two would mix.
- **SQLite, pickle**: protect no more than a file and cannot be read or edited by hand. Reading a pickle can run code.
- **Encrypted secrets in git**: git keeps every old version, so one leaked key opens them all.
- **Secrets added to requests outside the sandbox**, so that an agent never sees them (Agent Substrate does that): the strongest protection, but it needs a proxy that opens all of the agent's TLS connections. Perhaps later.
- **macOS Keychain**: usually locked for a login over SSH. Perhaps later.
- **An encrypted folder for each project**, open only while somebody works on it: a possible storage provider for very sensitive projects. Later.

## Appendix: recommended setup of the disk
**cl9 assumes an encrypted disk.** After a start, somebody has to give a password before any project can be used. Between projects on a running machine, Unix users and the sandbox keep them apart.

- **macOS**: FileVault, unlocked by the login. It has to be turned on; `cl9 doctor` checks it.
- **A Linux computer with a screen**: LUKS for the whole disk, chosen in the installer.
- **A Linux server that is reached by SSH only, with one partition**: the system stays as it is and boots without a password. All of `/home` lies in one encrypted file (LUKS). Root logs in with an SSH
  key, which is in `/root` and so readable before the unlock, and opens it.

Once, as root, with all agents stopped and a backup made. *Not tried as a whole yet.*
```sh
fallocate -l 30G /var/lib/home.luks && chmod 600 /var/lib/home.luks   # real space, not sparse: a full disk would damage it
cryptsetup luksFormat /var/lib/home.luks                              # asks for the passphrase; keep it in the password manager
cryptsetup open /var/lib/home.luks home && mkfs.ext4 /dev/mapper/home
mount /dev/mapper/home /mnt && rsync -aHAX --numeric-ids /home/ /mnt/ # then compare; delete the old files only after a restart was tried
```
After every start, from the owner's computer: `ssh -t root@SERVER unlock`. `/usr/local/sbin/unlock`:
```sh
#!/bin/sh
set -eu
mountpoint -q /home && { echo "already unlocked"; exit 0; }
[ -e /dev/mapper/home ] || cryptsetup open /var/lib/home.luks home
mount /dev/mapper/home /home
# services of the users, such as cl9d, could not start without their home
for u in $(ls /var/lib/systemd/linger 2>/dev/null); do systemctl restart "user@$(id -u "$u")"; done
echo unlocked
```
- **Swap** must not be on the disk in the clear: compressed memory (zram), or a partition encrypted with a random key at every start.
- What was on the disk unencrypted before may still be readable there after it was deleted, also in snapshots at the hoster. For very sensitive data: start with a new server.
