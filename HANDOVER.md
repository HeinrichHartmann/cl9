# Handover, 2026-12-30

Written before the node this project's agent ran on is wiped. **Stale after: 2027-01-31.** Then trust git and the ADRs over it.
This repo is public: names of machines and private projects are not in here. When it is read and moved to where it belongs, delete it.

## Before anything else: what is not in this repo
The tickets (beads, 94, of them 28 open), the agent's notes and its conversations were never published. They were packed on the old node into
a private folder that the owner copies off: `tickets.jsonl`, `memory/`, `dot-cl9.tgz`, `conversations.tgz`. Ask the owner for it.
- Tickets: `bd init` in a fresh clone, then `bd import tickets.jsonl`. **Never `bd dolt push` or any other beads sync:** the remote in
  `.beads/config.yaml` is this public repo.
- Notes: into Claude's `memory/` folder for this project; `cl9 doctor` or `cl9 backup restore` names the place.

## State
- The design of issue #82 is complete on main: secrets as files (#74), backup (#81), check of the disk (#83), broadcast to all nodes (#85).
  ADR 0025 section 10, 0028 and 0029 describe it.
- Tests: `make test` is the fast set, `make test-all` everything, CI always everything, five at a time.
- Release: 2.0.0a18 is prepared (PR #91), not published.
- Nothing else is in progress.

## Not tried yet
- Backup: a real bucket, macOS. First real test: back up an unimportant project, restore it with `--from` on another machine.
- Broadcast and `cl9 migrate location` between two real computers; both were only tried on one.
- Check of the disk: on a machine that is encrypted, and on a Mac. Its answers from LUKS, LVM and FileVault are written by hand in the tests.
- ADR 0029's appendix (all of `/home` in one LUKS file, `unlock` after a start) was never carried out as a whole. A new node is the
  chance for it: then nothing was ever on its disk in the clear.

## Known gaps (tickets)
- cl9-ci7: a backup that an isolated agent starts itself takes along the secrets of projects inside its own.
- cl9-gh9: `cl9 migrate location` stops with "No such file" when a file vanishes while it lists them, such as a lock of git's background
  maintenance. Nothing is damaged, a second try works. It makes a test in `test_migrate_location.py` fail now and then.
- cl9-k90: rare setups the check of the disk judges wrongly (btrfs on several devices, macOS volumes in unusual places, zram with a disk behind it).
- cl9-00t: `cl9 send` right after `agent start` can be lost.
- cl9-9mq: `agent start` in a new folder without isolation stops at Claude's trust prompt.

## Open, waits for the owner's go
- An encrypted layer for a single project, locked while the machine runs. Talked about, nothing decided: `fscrypt` on Linux, an encrypted
  sparse image (`hdiutil`) on macOS. The agent's conversations lie outside of the project's folder and would have to move along.
- Messages between isolated projects or nodes (#50), credentials for GitHub that expire (#62), the master's persona apart from AGENTS.md (#70).

## How the owner works with this agent
- Messages are often dictated: read for the intent. Short answers in plain English, with a clear recommendation.
- No code before a clear go in a design discussion. Finish what is designed; no extra commands.
- ADRs, docs and specs go straight to main; code through a branch, a PR and CI. A Sonnet subagent builds, an Opus subagent reviews.
- Review findings are input: decide now, later or drop. Prefer finish, mark and resume over absolute guarantees.
- Machines never synchronize their registries. No code paths for outdated projects; `doctor --fix` upgrades every project.
- Releases, changes to `.github/workflows`, and making anything public are the owner's decision.

## Lessons
- `make e2e-sudo` creates and removes Linux users: only on CI or in the VM.
- On a small machine `/tmp` may lie in memory: give pytest `--basetemp` on the disk, outside of any project (inside one, `bd` finds its real tickets).
- When CI is "cancelled" twice at the same place, suspect a test: one filled the memory of the machine.
- A branch built on another that was squashed: when main's tree equals the merged branch's, `git merge -s ours main` avoids the conflicts.
