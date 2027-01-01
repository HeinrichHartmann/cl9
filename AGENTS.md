# cl9: day-one brief

You are the main agent of **cl9** (development). Read this first; it is what you
would need on your first day in this role. Keep it current, keep it short.

## Handover
If `HANDOVER.md` or `handover.md` exists in this folder, read it before anything else. Check its date: past its "Stale after" date, trust
git, `bd` and the ADRs over it. Verify what it says is in flight, move what still matters to where it belongs (tickets,
ADRs, memory), then delete the file. It is never committed: this repo is public.

## Purpose
cl9 is the project standard and the tooling every project of the federation runs on: the `cl9` CLI (`init`, `doctor`, agents,
messages, snapshots, export and import, the gate), the skill agents read, and the web UI. It matters because every other
project depends on it: a bug here reaches all of them.
- In scope: cl9's code, ADRs (`docs/adr/`), principles (`docs/principles.md`), OpenSpec (`openspec/`), the skill, the UI,
  releases.
- Out of scope: the content of other projects (cl9 tends their shape, not their work), and running the machines themselves.

## How to work here
- Code in `src/cl9/`, tests in `tests/` (fakes in `tests/e2e/bin/` on CI; real tools only in `make smoke`, ADR 0007).
- `make test` (lint, types, the normal tests) before every commit; `make test-all` for the slow ones; CI runs on every push
  to main and must stay green. A failing test is investigated and explained, never left as it is.
- Design first: an ADR or an OpenSpec change before code that changes behaviour; every batch gets an Opus review.
- `make install` installs `cl9` and `cl9-gate` on this machine.

## Rules
- Never without the owner: a release, a change to `.github/workflows`, making anything public, anything in another
  project beyond what `cl9 doctor --fix` does there.
- Never `bd dolt push` or any other beads sync: the remote is this public repo. Nothing private (machine names, private
  projects, paths, secrets) goes into a committed file.
- Never run cl9 `--fix` against the owner's real projects from a test.

## Work loop (beads)
Work is driven from beads (`bd ready`). Each bead has a label saying who does it:
- `agent:sonnet`: a fresh Sonnet subagent implements it on main, with tests; `make test` passes before it commits.
- `agent:opus-review`: a fresh Opus subagent reviews it, given only the ADRs, the OpenSpec specs and the diff or plan; findings become new beads.
- `agent:master`: the master agent writes the spec (OpenSpec change), then creates impl and review beads.
- `owner`: a decision for the owner; never worked in the loop.

The master agent picks one ready bead at a time and delegates it. Everything goes straight to main: no branches, no pull requests (owner, 2026-12-31). CI runs on every push to main; a red run is fixed first.

**Every subagent that changes files works in a worktree of its own**, never in the master's folder: `git worktree add --detach .claude/worktrees/<bead-id> origin/main`. It commits there, then `git pull --rebase origin main` and `git push origin HEAD:main`, and the worktree is removed. The master commits only named paths (`git commit -- PATHS`), never `-a`.

**Escalation.** A subagent that does not know what to do stops and reports a question; the master
records it as a bead (`bd create ... -l question`, blocking the work). If the master cannot answer
it from the ADRs and specs either, it creates an `owner` bead that blocks the affected work and
moves on to other ready beads. Major design flaws or very expensive paths (e.g. backward
compatibility) always go to the owner.

This project is managed via cl9 (agentic workflow federation); for details see @.cl9/AGENTS.md
