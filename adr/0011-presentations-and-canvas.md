# ADR 0011: Presentations in `presentations/`; `cl9 canvas` is the project UI

**Date**: 2026-12-24
**Status**: Accepted; not built, 2026-12-24
**Related**: ADR 0001 (standard), 0002 (beads), 0005 (federation), 0010 (development flow)

## Context
cl9 is a managed agent environment: a standard shape for an agent-run project, with tools chosen
for each concern, existing projects brought into that shape and upgraded. Federation (index,
broadcast, start, messages) is fleet management on top. A managed product is expected to come
with a UI.

The prototype Agent Canvas (github HeinrichHartmann/agentcanvas, 2026-12-21..23, ~6.5 h) showed
the value of one browser view over a project's tasks (beads), wiki and an agent-curated slide
deck with comments. It is a throwaway: its core is shaped around Herdr, and it has no other users.

Tasks and wiki fit a cl9 UI naturally because they are standardised data in every project. A
slide deck did not, as long as presentations were free-form files somewhere. Standardising where
presentations live and how they are labelled removes that mismatch.

## Decision

### 1. Presentations are a standard project folder: `presentations/`
- Every cl9 project has a committed top-level `presentations/` folder, next to `wiki/` (knowledge)
  and `.beads/` (tasks). One folder per deck: `presentations/<yyyy-mm-dd-name>/slides.md`, its
  images beside it. Top level, not a dot folder: dot folders hold tool state, presentations are
  human-facing content like the wiki. This is the most common community layout for several
  Slidev/Marp decks in one repo (`presentations/`, then `slides/`, `decks/`); existing tools pick
  it up without configuration. No agent-specific standard exists (researched 2026-12-24).
- "canvas" is the name of the UI (`cl9 canvas`), not of a folder.
- Format: Markdown slides in Slidev syntax (slides separated by `---`, frontmatter first), so the
  prototype's format and components carry over.
- Each deck starts with a small header: `title`, `date`, `kind` (`briefing`, `design`, `review`,
  … free-form, `briefing` has a defined meaning below).
- `init` and `doctor --fix` create `presentations/` (with a template deck); `doctor` checks the folder
  and each deck's header, never the content (as for the wiki).
- The master agent owns the decks; `.cl9/AGENTS.md` says where they are and that a briefing follows
  the standard structure: Needs you, Goal, Milestones, Progress, Since last, Confidence and risks.

### 2. `cl9 canvas` is the project UI
- A local, loopback-only web UI per project with three views over standard data: **tasks**
  (beads), **wiki**, **presentations** (`presentations/`). Portrait rendering for mobile is a UI option.
- Comments on a deck reach the master agent through cl9's own transport (`cl9 send`,
  `.cl9/msgs/`, ADR 0005 §5), with the same guards; no separate delivery path.
- Agent Canvas is not a dependency; what is worth keeping (deck format, components, comment UX)
  is brought into cl9.

### 3. Fleet view: the board meeting
- A board meeting is broadcast plus a known place: `cl9 broadcast send "Create a briefing
  presentation in presentations/"`, `cl9 broadcast msg show <id>` tracks who replied.
- The fleet view (later `cl9 global canvas`) shows each registered project's newest
  `kind: briefing` deck (latest date prefix) side by side. No prose is assembled by cl9.

## Open decision
- **UI runtime.** (a) Slidev, i.e. a Node dependency started by `cl9 canvas`; keeps the component
  library and the live-reload deck. (b) A small Python-served page that renders the Markdown decks
  itself; no Node, fewer slide features. To be decided in the OpenSpec change for `cl9 canvas`.

## Consequences
+ Presentations become standard data like tasks and wiki; the UI is a view, federation collects.
+ One transport for anything sent to an agent.
- A new committed folder in every project (`doctor --fix` adds it; the next standard bump).
- Option (a) adds Node to cl9's runtime requirements.

## Implementation status (2026-12-24)
- **Not built.** Next: OpenSpec changes for `presentations/` in the standard (with migration), then
  `cl9 canvas` (project views), then the fleet view.
