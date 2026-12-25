## Why
A cl9 project has standard places for tasks, wiki and slides, but no way to look at them from a phone
or across projects (ADR 0011). The prototype on `spike/ui` proved the shape; this makes it part of cl9.

## What Changes
- `cl9 ui`: a read-only, mobile-first web UI over one project's tasks, wiki and slides.
- `cl9 global ui`: the same UI for every indexed project, with a project selector that also shows
  each master's state.
- The built frontend ships inside the package; no Node at runtime.
- Out of scope: comments and notifications (ADR 0012), `slides/` in the project standard, Slidev.

## Capabilities
### New Capabilities
- `ui`: the web UI, its data, live updates and project selector.
### Modified Capabilities
(none)

## Impact
New `src/cl9/ui/`, `ui/` (Vue sources), two commands, `make ui` / `make ui-check`, a CI step with Node.
