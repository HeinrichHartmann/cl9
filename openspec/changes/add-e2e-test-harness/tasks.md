# Tasks

## 1. Global state location

- [ ] 1.1 Add one helper for the global state directory (`$CL9_HOME`, default `~/.cl9`) and route all global writes through it; verify with a unit test for both default and override
- [ ] 1.2 Remove `CL9_ROOT`: `cl9 ls` takes an explicit folder, `children_of()` takes the folder to search; verify unit tests pass with `CL9_ROOT` set to a bogus path
- [ ] 1.3 Update `docs/design.md` §10 and ADR 0005 to state "no projects root; the index is the source of truth"; verify by grep that `CL9_ROOT` no longer appears in src/ or docs/

## 2. Test layout

- [ ] 2.1 Move existing tests to `tests/unit/`, register the `e2e` marker in `pyproject.toml`, add `make e2e`; verify `make test` still passes all unit tests and `make e2e` selects nothing yet

## 3. Sandbox and portfolio builder

- [ ] 3.1 Sandbox fixture: temp `HOME`, `CL9_HOME`, `PATH` with `tests/e2e/bin` first, helper to run `cl9` as a subprocess; verify a test that lists the real `~/.cl9`, `~/.claude`, `~/.agents` mtimes before and after shows no change
- [ ] 3.2 Portfolio builder: `project(name, type, parent, upstream, envrc)` creating git repo, initial commit, optional bare `origin`, then `cl9 init`; verify a three-project test (one parent link, one upstream that accepts a push)
- [ ] 3.3 Playground preset: wiki pages (valid and one invalid header), loose files, real `bd` with seeded issues; skip without `bd`; verify `cl9 doctor` flags the invalid page and `bd list` shows the issues
- [ ] 3.4 Old-project preset: v1 leftovers in `.cl9/`, legacy fenced section in `AGENTS.md`, own brief text; verify `cl9 doctor` reports it and `cl9 doctor --fix --yes` cleans it while the brief text survives

## 4. Fake Claude

- [ ] 4.1 `tests/e2e/bin/claude` (POSIX sh): `--resume <id>` or new id, banner, input loop, TERM/HUP → `SessionEnd`; verify start time < 1 s and the banner shows the resumed id
- [ ] 4.2 Hook events: call `.cl9/hooks/status.sh` with Claude-shaped JSON for SessionStart / UserPromptSubmit / Stop / Notification / SessionEnd, skip silently when absent; verify with a stub hook that records the event order
- [ ] 4.3 Message reply: detect "reply with `cl9 msg reply <id>`" and run it with a canned reply (until `cl9 msg` exists, verify against a stub `cl9` on PATH that records the call)
- [ ] 4.4 Switches `FAKE_CLAUDE_DELAY`, `FAKE_CLAUDE_TRUST`, `FAKE_CLAUDE_BLOCK`; verify the trust prompt fires `Notification` and blocks input until answered

## 5. Private tmux

- [ ] 5.1 tmux helper: unique socket, `-f /dev/null`, start / list panes / capture / kill, polling waits with captured pane on timeout; skip without tmux; verify the fake runs in a pane and its banner is captured, and the default tmux server is untouched

## 6. Lifecycle story

- [ ] 6.1 `tests/e2e/test_lifecycle.py`: build a portfolio (three plain projects, playground, old project), run `cl9 doctor` on each, `cl9 doctor --fix --yes`, assert no errors remain and own content survived; verify `make e2e` passes and the full `make test` finishes in under 30 s
- [ ] 6.2 Document how to run and extend the harness (README "Testing" section, pointing to ADR 0007 and this spec); verify the documented commands run as written

## Workflow follow-up

- Archive the change after review; later federation changes extend `test_lifecycle.py` with their stage.
