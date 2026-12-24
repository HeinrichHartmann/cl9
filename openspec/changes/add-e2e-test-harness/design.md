# Design

## Context

See proposal.md (Why). Current state: one test module (`tests/test_cl9.py`, 18 tests) using
`CliRunner` and plain functions, `bd` monkeypatched, `HOME` and `CL9_ROOT` redirected per test.
`CL9_ROOT` is read in `manifest.portfolio_root()` and used by `projects()`, `children_of()` and the
default of `cl9 ls`. No process is ever started; tmux 3.x and `bd` 1.3.4 are installed on the
owner's machine. Testing philosophy: ADR 0007.

## Goals / Non-Goals

**Goals:**
- Exercise real cl9 commands as subprocesses (the installed entry point via `uv run cl9`), real git,
  real `bd`, a real tmux server, in a sandbox.
- One place to grow the lifecycle story as federation features land.

**Non-Goals:**
- Testing real Claude or Herdr; testing screen output beyond "banner seen / text arrived".
- Coverage targets; property or load testing.

## Decisions

**Subprocess, not CliRunner, for e2e.** E2e tests call `cl9` as a process with a constructed
environment. This catches entry-point, environment and `direnv`-style issues CliRunner hides. Unit
tests keep CliRunner. Alternative: CliRunner everywhere, faster but misses the wiring bugs we care
about. Isolation uses only cl9's own overrides; `HOME`, `PATH` and git config stay untouched
(redirecting `HOME` breaks uv's cache, git identity and other tools):
- `CL9_HOME` and `CL9_SKILL_HOME` point to per-test temp folders; `CL9_CLAUDE` to the fake;
- cl9 is called as the venv's binary (next to `sys.executable`), which is fast and works with the
  owner's normal uv setup;
- `TMUX`, `TMUX_PANE`, `CLAUDE_*`, `HERDR_*` are removed from the environment;
- a guard fixture snapshots `pgrep -x claude` before and after each test and fails on new processes,
  and `find ~/.cl9 ~/.claude ~/.agents -newer <marker>` must be empty after the suite.

**Fake Claude as a POSIX `sh` script in `tests/e2e/bin/fake-claude`, selected via `CL9_CLAUDE`.** Starts in milliseconds, no
interpreter dependency, readable. Session id: `--resume <id>` or a generated id
(`date +%s` + `$$`). It reads its hook commands from the project's `.claude/settings.local.json` (the fixed shape
cl9 writes, ADR 0006; extracted with `sed`, no jq) and pipes
`{"session_id":…, "hook_event_name":…, "cwd":…}` JSON to them; without hooks it skips them. Message handling: `sed` extracts the id from
"reply with `cl9 msg reply <id>`" and pipes a canned reply into `cl9 msg reply <id>`. Switches:
`FAKE_CLAUDE_DELAY` (seconds per turn), `FAKE_CLAUDE_TRUST=1`, `FAKE_CLAUDE_BLOCK=1`. Traps TERM/HUP
to fire `SessionEnd`. Alternative: a Python fake, more expressive but slower to start and further
from how a real binary behaves under tmux.

**tmux helper.** A small test helper wraps `tmux -L <socket> -f /dev/null` (no user config): start
server, list panes with `#{pane_id} #{@cl9_project} #{pane_current_command}`, `capture-pane`, kill
server. Waiting uses polling with a 2 s timeout on files or pane content, never fixed sleeps;
the only timing assertion is "fake banner within 1 s". The tmux screen-manager adapter itself is built in the federation change that needs it;
this change provides the harness helper and a smoke test that the fake runs and is visible in tmux.

**Portfolio builder as a pytest fixture returning a small builder object.** Declarative
`project(name, type=…, parent=…, upstream=True, envrc=False)` → creates folder, `git init`, initial
commit, optional bare repo as `origin`, then runs `cl9 init` as a subprocess. Playground and old
project are named presets built on it. Real `bd` is used for the playground issues
(`bd create … --json`); the builder skips the test if `bd` is missing.

**Overrides in one module.** One module reads `CL9_HOME`, `CL9_SKILL_HOME` and `CL9_CLAUDE`;
nothing else reads them. `skills.py` takes its base from `CL9_SKILL_HOME`; every place that builds a
Claude command line (resume commands, later `start`) substitutes `CL9_CLAUDE` for `claude`.

**`CL9_HOME` and the index.** The index (`index.toml`: `next_id` + `[[project]] id, path, registered`) is read and
written by one module, atomically (temp file + rename, guarded by a lock file for concurrent
`init`). `init` registers; listing, `doctor` and the `.cl9/AGENTS.md` generator read projects and
children from the index only. `CL9_ROOT` and folder scans are removed; no backward compatibility:
the owner re-runs `cl9 init` once on existing projects to register them.

**Layout.** `tests/unit/` (existing tests moved), `tests/e2e/` (conftest with fixtures,
`bin/claude`, `tmux.py` helper, `test_lifecycle.py`). Marker `e2e` registered in `pyproject.toml`;
`make test` runs all, `make e2e` runs `-m e2e`.

## Risks / Trade-offs

- [Flaky timing with tmux and background processes] → poll on observable files with a timeout,
  fail with the captured pane on timeout, no fixed sleeps.
- [`bd` behaviour changes upstream (auto-commit, layout)] → the playground test pins what we rely
  on; a failure there is the early warning we want.
- [Fake drifts from real Claude] → the fake implements only the documented hook contract
  (ADR 0006); when Claude's behaviour surprises us, add it to the fake first, then fix cl9.
- [`bd` writes a Dolt database per project, slower than the rest] → only the playground uses `bd`;
  other projects skip beads (`bd` absent from their `PATH` or a flag on the builder).

## Migration Plan

Move existing tests to `tests/unit/` and switch them from `CL9_ROOT` to `CL9_HOME`. Owner's
portfolio: run `cl9 init` once in each of the 18 projects to register them (manifests already
exist, so nothing else changes). No compatibility code.
