# ADR 0029: The disk is trusted; keys and secrets are files

**Date**: 2026-12-30
**Status**: Accepted; not built (#74, #83)
**Changes**: replaces section 2 of ADR 0023 and its gopass store; ADR 0016 (the part `Secrets` goes away), 0028 (backups use these keys)
**Related**: issues #82 (the whole design), #74 (keys and secrets), #83 (check of the disk), #81 (backup); ADR 0021 (Unix users)

## Context
ADR 0023 kept secrets in gopass so that a leaked disk shows none. But the project's files, tickets and conversations lie next to it unencrypted, and they are as sensitive. gopass also has to be
installed before a project is complete, and every store has to be unlocked after a reboot.

## Decision

### 1. Each layer has one job
| Threat | Protected by |
|---|---|
| The machine is off: stolen or discarded disk, a copy of it at the hoster | **disk encryption**, set up on the machine, not by cl9 |
| Another project on the running machine | **Unix users and file permissions** (ADR 0021) |
| Whoever can read the backup | **encryption by cl9** (ADR 0028) |

cl9 relies on the disk and does not encrypt on it once more. After a reboot the owner unlocks the disk once, and that covers everything.

**What none of this protects**: a running machine somebody has broken into, and what an agent itself sends out.

### 2. `cl9 doctor` checks the disk
- It warns when the folder of a project, cl9's own folder or the swap is not on an encrypted device. On Linux it looks for a `crypt` device below the file system, on macOS it asks FileVault.
  Neither needs root. If it cannot tell, it says so.
- A warning, not an error: the project works without, and the owner decides which machine needs it.

### 3. Every project has a key pair from `cl9 init`
- `.cl9/key.pub`, and `.cl9/key`, readable only by the project's Unix user (0600). A project that is there already gets them from `cl9 doctor --fix`. They are never replaced silently.
- Made with **`pyrage`**, which is `age` as a Python package and is installed with cl9. Nothing else has to be there, and nothing is asked.
- They move with the project. `.cl9/` is ignored by git; `cl9 doctor` reports an error when a key or a secret is tracked, or when others can read it.
- Projects under the same Unix user can read each other's keys, as they can read each other's files today. Who needs them apart gives them users of their own.

### 4. Secrets are files
- `.cl9/secrets/NAME`, for example `.cl9/secrets/github/token`: 0600, in folders with 0700. `cl9 secret set NAME` reads the value from the terminal without showing it, or from stdin; `cl9 secret list` shows the names.
- How they reach the agent stays as in ADR 0023 §1 and §3: a part declares, the environment provides. A new value arrives at the next start.
- gopass, `[secrets] provider`, `cl9 secret unlock` and `lock` go away. Nothing is converted: whoever uses a store copies its entries first.

### 5. The owner's key
- A key pair as well. The private key is on the owner's own machines, whose disks are encrypted, and is the recovery code in a password manager or on paper. It is never on a machine that only runs projects.
- `cl9 owner init` makes it and shows the recovery code once. On a new laptop, `cl9 owner join` prints a public key made for this; `cl9 owner admit KEY` on an old one prints the owner's key encrypted
  for it, to be pasted there. Or the recovery code is typed in. No project and no backup changes.
- A machine that only runs projects gets the public key once: `cl9 owner set KEY`. It is needed for the first backup, not for `cl9 init`.
- When a laptop is stolen while it was unlocked: a new owner's key, new passwords for the backups, and new secrets.

### 6. Public keys are found through the registry
- Whenever cl9 reads a project for the registry, it takes note of its public key, in `~/.cl9/state/keys.json`: uuid, name, key. So a project can be named instead of its key. Each machine finds out for
  itself; nothing is synchronized (ADR 0025).
- **The first key seen stays.** When a project shows another one later, cl9 warns and goes on with the first until somebody confirms the new one, as SSH does with a server.
- The owner's key is never taken from a scan.
- `cl9 trust PROJECT|KEY` lets another project read this one's backups; `cl9 trust` lists who can. Adding a reader asks for a yes on the terminal: an agent does not decide it.

**Later**: signed messages between projects. `age` encrypts and does not sign, so signing needs a second key.

## Consequences
+ `cl9 init` is complete at once, with no program to install first.
+ One action after a reboot, for everything on the machine.
- **On a machine without disk encryption, secrets are in the clear on the disk.** Before, those in gopass were not. `cl9 doctor` says so.
- An agent can read all secrets of its project at any time.

## Considered and rejected
- **gopass for each project** (ADR 0023): protects only the secrets, not the files next to them.
- **Python's standard library**: has no key pairs. Writing the cryptography ourselves is out of the question.
- **`ssh-keygen`**: makes key pairs, but cannot encrypt for a reader.
- **Encryption by cl9 in user space** (FUSE, one folder for each project): slower, and one more program between every agent and its files, for what the kernel does already.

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
