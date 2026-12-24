# Tasks

## 1. Global state and project index

- [x] 1.1 Overrides module: `CL9_HOME` (default `~/.cl9`), `CL9_SKILL_HOME` (default `HOME`, used by `skills.py`), `CL9_CLAUDE` (default `claude`, put in place of `claude` in resume commands), `CL9_BIN` (default `cl9`); verify unit tests for defaults and overrides, and that `cl9 skill install` with `CL9_SKILL_HOME` set writes nothing under the real `~/.agents`/`~/.claude`
- [x] 1.2 Index module: `index.toml` with `next_id` and `[[project]] id, uuid, path, registered`, resolved paths; verify unit tests for ids 1..N, lookup by uuid (also via a symlinked path), removed ids are not reused (entry removed by editing the file)
- [x] 1.3 Manifest gets `uuid`, `id`, `parent_uuid`; `STANDARD = 2`; `cl9 init` creates only what is missing from templates, never modifies existing files or tool state except the supported mutations (append `.cl9/` to `.gitignore`, add the pointer section to `AGENTS.md`/separate `CLAUDE.md`, both idempotent), refuses when a manifest exists, and registers; `doctor` classifies by uuid (unregistered / moved / copied) and warns on duplicate names and ambiguous parent names; `doctor --fix` registers, updates moved paths, fills `parent_uuid`; children resolve via `parent_uuid`, else name (lowest id + warning); listing, `doctor` and the `.cl9/AGENTS.md` generator read projects and children from the index only; `doctor` reports an unregistered project; remove `CL9_ROOT` and all folder scans; verify unit tests (child in an unrelated folder is listed by its parent after the parent's `doctor --fix`; a child's `init` changes no file in the parent; unregistered folder is invisible; `init` leaves existing wiki and beads byte-identical and changes `AGENTS.md`/`.gitignore` only by the supported mutations; second `init` refuses) and that `CL9_ROOT` no longer appears in src/
- [x] 1.4 Migration framework and migration 0002 (standard 1 → 2: uuid, registration + id, `parent_uuid`), run first by `doctor --fix`, on raw TOML; normal commands refuse standard 1; verify unit tests (standard-1 manifest migrated; content unchanged; second run is a no-op)
- [x] 1.5 `cl9 init --tasks-provider beads|none` and `--screen-manager herdr|tmux|none` (defaults `beads`, `herdr`), written to the manifest; `none` skips that provider's init steps and doctor checks; verify unit tests (`--tasks-provider none` runs no `bd` and doctor reports no tracker finding; values round-trip through the manifest)
- [x] 1.6 Update `docs/design.md` §10 and ADR 0005: no projects root, the index is the only source, no backward compatibility; verify by grep that no doc mentions `CL9_ROOT` or folder scanning

## 2. Test layout

- [x] 2.1 Move existing tests to `tests/unit/` and switch them from `HOME`/`CL9_ROOT` to the cl9 overrides, register the `e2e` marker in `pyproject.toml`, add `make e2e`; verify `make test` still passes all unit tests and `make e2e` selects nothing yet

## 3. Sandbox and portfolio builder

- [x] 3.1 Sandbox fixture: temp `CL9_HOME` and `CL9_SKILL_HOME`, `CL9_CLAUDE` = the fake, `CL9_BIN` = the venv's dev `cl9`, `TMUX*`/`CLAUDE_*`/`HERDR_*` removed, `HOME`/`PATH`/git config untouched, helper running the dev `cl9` as a subprocess; verify: every subprocess env has the four overrides, `cl9 --version` (direct and via `CL9_BIN`) is the working tree's version, and the cl9-owned real paths (`~/.cl9`, `~/.claude/skills/cl9`, `~/.agents/skills/cl9`) are unchanged after the suite
- [x] 3.2 Portfolio builder: `project(name, type, parent, upstream, envrc, tasks_provider)` (default `none`; only the playground uses `beads`) creating git repo, initial commit, optional bare `origin`, optional `.envrc` (never `direnv allow`), then `cl9 init`; verify a three-project test (one parent link, one upstream that accepts a push)
- [x] 3.3 Playground preset: wiki pages (valid and one invalid header), loose files, real `bd` with seeded issues; skip without `bd`; verify `cl9 doctor` flags the invalid page and `bd list` shows the issues, and check once whether `bd init`/`bd create` write anything under `HOME` (if so, redirect with bd's own settings and note it in design.md)
- [x] 3.4 Old-project preset, written directly: standard-1 manifest (no uuid/id), legacy fenced section in `AGENTS.md`, own brief text, existing wiki, unregistered; verify `cl9 doctor` reports pending migrations and `cl9 doctor --fix --yes` migrates and registers it, removes the legacy section, and the brief text and wiki survive

## 4. Fake Claude

- [ ] 4.1 `tests/e2e/bin/fake-claude` (POSIX sh): `--resume <id>` or new id, banner, input loop, TERM/HUP → `SessionEnd`; verify start time < 1 s and the banner shows the resumed id
- [ ] 4.2 Hook events: read hook commands from the project's `.claude/settings.local.json` and run them with Claude-shaped JSON for SessionStart / UserPromptSubmit / Stop / Notification / SessionEnd, skip silently without hooks; verify with a stub hook registered in `settings.local.json` that records the event order
- [ ] 4.3 Message reply: detect "reply with `cl9 msg reply <id>`" and run `cl9 msg reply <id>` with a canned reply on stdin; verify against a stub `cl9` (the fake calls `${CL9_BIN:-cl9}`) that records the call and its stdin (the msg change adds the real check)
- [ ] 4.4 Switches `FAKE_CLAUDE_DELAY`, `FAKE_CLAUDE_TRUST`, `FAKE_CLAUDE_BLOCK`; verify the trust prompt fires `Notification` and blocks input until answered, and the permission block fires `UserPromptSubmit` then `Notification` with no `Stop` until released

## 5. Private tmux

- [ ] 5.1 tmux helper: unique socket, `-f /dev/null`, start / list panes / capture / kill, polling waits with captured pane on timeout; skip without tmux; verify the fake runs in a pane and its banner is captured, and the default tmux server is untouched

## 6. Lifecycle story

- [ ] 6.1 `tests/e2e/test_lifecycle.py`: build a portfolio (three plain projects, playground, old project), run `cl9 doctor` on each, then `cl9 doctor --fix --yes` on each in two passes (so parents list children registered after them), then assert all are in the index with ids 1..5 and the only remaining WARN/ERROR finding is the playground's invalid wiki page (INFO findings are ignored) and own content survived (the old-project preset is the regression test for the legacy fenced section); verify `make e2e` passes and the full `make test` finishes in under 30 s
- [ ] 6.2 Document how to run and extend the harness (README "Testing" section, pointing to ADR 0007 and this spec); verify the documented commands run as written

## Workflow follow-up

- Archive the change after review; later federation changes extend `test_lifecycle.py` with their stage.
