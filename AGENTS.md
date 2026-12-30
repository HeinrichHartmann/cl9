# cl9: day-one brief

You are the main agent of **cl9** (development). Read this first; it is what you
would need on your first day in this role. Keep it current, keep it short.

## Handover
If `HANDOVER.md` or `handover.md` exists in this folder, read it before anything else. Check its date: past its "Stale after" date, trust
git, `bd` and the ADRs over it. Verify what it says is in flight, move what still matters to where it belongs (tickets,
ADRs, memory), then delete the file. It is never committed: this repo is public.

## Purpose
What this project is, its goal and its boundary (in scope / out of scope), and why it matters.

## How to work here
Where code and documents live, tools, commands, deploy and review rules.

## Rules
What you must never do without asking.

## Work loop (beads)
Work is driven from beads (`bd ready`). Each bead has a label saying who does it:
- `agent:sonnet`: a fresh Sonnet subagent implements it on branch `feat/<bead-id>`, with tests.
- `agent:opus-review`: a fresh Opus subagent reviews it, given only the ADRs, the OpenSpec specs and the diff or plan; findings become new beads.
- `agent:master`: the master agent writes the spec (OpenSpec change), then creates impl and review beads.
- `owner`: a decision for the owner; never worked in the loop.

The master agent picks one ready bead at a time, delegates it, and merges feature branches through a PR once CI passes. ADR, docs and planning (OpenSpec) edits go straight to main; PR + CI is for code.

**Escalation.** A subagent that does not know what to do stops and reports a question; the master
records it as a bead (`bd create ... -l question`, blocking the work). If the master cannot answer
it from the ADRs and specs either, it creates an `owner` bead that blocks the affected work and
moves on to other ready beads. Major design flaws or very expensive paths (e.g. backward
compatibility) always go to the owner.

This project is managed via cl9 (agentic workflow federation); for details see @.cl9/AGENTS.md
