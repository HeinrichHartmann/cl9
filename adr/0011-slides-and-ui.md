# ADR 0011: `slides/` in the standard; `cl9 ui` shows tasks, wiki and slides

**Date**: 2026-12-24
**Status**: Accepted; not built, 2026-12-24
**Related**: ADR 0001 (standard), 0002 (beads), 0005 (federation), 0010 (development flow)

## Context
cl9 is a managed agent environment: a standard shape for an agent-run project, with tools chosen
for each concern, existing projects brought into that shape and upgraded. Federation is fleet
management on top. A managed product is expected to come with a UI.

The prototype Agent Canvas (github HeinrichHartmann/agentcanvas, 2026-12-21..23, ~6.5 h) showed
the value of one browser view over a project's tasks, wiki and slide decks. It is a throwaway (its
core is shaped around Herdr, no other users). A UI fits cl9 when it is a view over standardised
data; tasks (beads) and wiki already are, presentations need a standard place.

## Decision

### 1. Slide decks live in `./slides/`
- Every cl9 project has a committed top-level `slides/` folder for decks the project keeps.
  One folder per deck: `slides/<yyyy-mm-dd-name>/slides.md`, its images beside it.
- Format: Markdown slides in Slidev syntax (slides separated by `---`, frontmatter first) with a
  small header: `title`, `date`.
- This is the most common community layout for several Slidev/Marp decks in one repo
  (`presentations/`, then `slides/`, `decks/`); no agent-specific standard exists (researched
  2026-12-24); the owner chose `slides/` as the word that fits. Top level, not a dot folder: dot
  folders hold tool state.
- `init` and `doctor --fix` create the folder; `doctor` checks deck headers, never content.

### 2. `cl9 ui`
- Starts a local, loopback-only server with views over the project's standard data:
  **tasks** (beads), **wiki**, **slides**, as the three top-level navigation items. That is all it
  does. Mobile first.
- `cl9 global ui` is the same UI with a project selector fed by the index.
- Agent Canvas is not a dependency; what is worth keeping (deck rendering, components) is brought
  into cl9.

### 3. Nothing special for status or board meetings
- cl9 defines no status deck, master presentation or board-meeting format. An agent that wants to
  compile one does so with the existing commands (`cl9 broadcast send`, `cl9 broadcast msg show`)
  and writes the result as an ordinary deck in `slides/`. Collected data stays where the send/collect
  flow puts it: in each project's `.cl9/` (ADR 0005 §5).

## Open decision
- **UI runtime.** (a) Slidev, i.e. a Node dependency started by `cl9 ui`; keeps the component
  library and live reload. (b) A small Python-served page that renders the Markdown decks itself;
  no Node, fewer slide features. To be decided in the OpenSpec change for `cl9 ui`.

## Consequences
+ Presentations become standard data like tasks and wiki; the UI is only a view.
+ No new concepts beyond a folder and a command.
- A new committed folder in every project (a standard bump with migration).
- Option (a) adds Node to cl9's runtime requirements.

## Implementation status (2026-12-24)
- **Not built.** Next: OpenSpec changes for `slides/` in the standard (with migration), then
  `cl9 ui`.
