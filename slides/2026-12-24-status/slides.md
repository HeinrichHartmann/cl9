---
title: cl9 status
date: 2026-12-24
---

# cl9 status

24 December 2026

One standard shape for every agent-run project, and one place to look after them all

---

# Where it stands

- **19 projects** in the index, all on the same standard
- `init`, `doctor --fix`, `broadcast`, `start` and `send` are built and in use
- `cl9 global ui`: tasks, wiki and slides of every project on the phone. Prototype, on its own branch
- Every change goes through tests and CI before it lands on main

---

# Recent activity

- `doctor --fix` now works on projects with uncommitted work
- Finding the master agent however it was started: built, in final review
- UI: project selector, live updates, smooth swiping
- Design for comments from the UI to the agent agreed (ADR 0012)

---

# Missing for a v1

- UI merged into main; it is still a prototype
- Comments and notifications in the UI
- `slides/` as part of the standard, created by `doctor`
- Known bugs: `init .` writes an empty name; `start` reports success when the agent exits at once

---

# Concerns

- The UI listens on the whole network without a login. Fine for reading, not once it can send messages
- Cloud Admin fails `doctor`: it has no tracker of its own inside the box repo
- opencode agents are not tracked, only Claude

**Success:** every project can be checked, updated and messaged with one command, and read from the phone
