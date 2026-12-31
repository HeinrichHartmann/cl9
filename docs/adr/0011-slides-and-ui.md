# ADR 0011: `slides/` in the standard; `cl9 ui` shows tasks, wiki and slides

**Date**: 2026-12-24
**Status**: Accepted; §2 built 2026-12-25, §1 not yet in the standard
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
- Starts a local server (loopback unless `--host` says otherwise; no login) with views over the project's standard data:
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

### 4. Runtime: a Vue app served by Python (2026-12-25)
- The frontend is Vue 3 + Vite in `ui/`; its build is committed under `src/cl9/ui/static/` and served
  by a Python standard-library server. Node is needed only to build, never to run.
- Decks are split at `---` and rendered as Markdown. Slidev components and themes are not rendered;
  whether rich decks need that is open until the owner has seen them in the UI.

## Consequences
+ Presentations become standard data like tasks and wiki; the UI is only a view.
+ No new concepts beyond a folder and a command.
- A new committed folder in every project (a standard bump with migration).
- Without a login, `--host` shows every indexed project to whoever can reach the port.

## Implementation status (2026-12-25)
- **Built**: §2 and §4 (`cl9 ui`, `cl9 global ui`; spec `ui`).
- **Not built**: `slides/` in the standard with its migration (§1); comments (ADR 0012).
