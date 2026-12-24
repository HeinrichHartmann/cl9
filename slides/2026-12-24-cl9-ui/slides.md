---
title: cl9 ui
date: 2026-12-24
---

# cl9 ui

One view over every agent-run project

Tasks · Wiki · Slides — mobile first

---

# Why

- cl9 is a **managed agent environment**
- Every project has the same shape: brief, tasks, wiki, slides
- Same shape → one UI for all of them

---

# What you see

| Tab | Source |
|---|---|
| Tasks | beads (`bd list`) |
| Wiki | `wiki/*.md` |
| Slides | `slides/<date-name>/slides.md` |

Swipe left/right between cards. Updates arrive live.

---

# Next

1. Federation: `cl9 global ui`, one server for all projects
2. Comments: long-press → message to the master agent (ADR 0012)
3. Notifications: `.cl9/notifications.jsonl`
