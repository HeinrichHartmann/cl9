# Design

## Context

See proposal.md (Why). Current state: one test module (`tests/test_cl9.py`, 18 tests) using
`CliRunner` and plain functions, `bd` monkeypatched, `HOME` and `CL9_ROOT` redirected per test.
`CL9_ROOT` is read in `manifest.portfolio_root()` and used by `projects()`, `children_of()` and the
default of `cl9 ls`. No process is ever started; tmux 3.x and `bd` 1.3.4 are installed on the
owner's machine. Testing philosophy: ADR 0007.

## Goals / Non-Goals

**Goals:**
- Exercise real cl9 commands as subprocesses (the dev build's entry point in the venv), real git,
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
  `CL9_BIN` to the dev build;
- cl9 is called as the venv's binary (next to `sys.executable`), the working tree's build, never the
  installed `cl9`;
- `TMUX`, `TMUX_PANE`, `CLAUDE_*`, `HERDR_*` are removed from the environment;
- no application state under `HOME` (caches are fine): the builder never runs `direnv allow`;
  bd checked once (task 3.3, bd 1.3.4): its issue data is embedded Dolt inside the project, but
  every bd call queues an anonymous usage-metrics file under `~/.beads/eventsData/`. bd's own
  switch `DO_NOT_TRACK=1` suppresses it, so the sandbox sets it for all subprocesses; bd only
  reads `~/.config/bd/config.yaml`;
- no machine-wide process inspection: the fake is found by its path (`.../fake-claude` in process arguments; its process name is `sh`); tests find processes only via
  the private tmux server (`#{pane_pid}` and its descendants);
- a suite-level check compares the cl9-owned real paths (`~/.cl9`, `~/.claude/skills/cl9`,
  `~/.agents/skills/cl9`) before and after; nothing else under `HOME` is scanned (live Claude
  sessions write there constantly).

**Fake Claude as a POSIX `sh` script in `tests/e2e/bin/fake-claude`, selected via `CL9_CLAUDE`.** Starts in milliseconds, no
interpreter dependency, readable. Session id: `--resume <id>` or a generated id
(`date +%s` + `$$`). It reads its hook commands from the project's `.claude/settings.local.json` (the fixed shape
cl9 writes, ADR 0006; extracted with `sed`, no jq); it calls back into cl9 as `${CL9_BIN:-cl9}` and pipes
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
commit, optional bare repo as `origin`, optional `.envrc` (never allowed), then runs `cl9 init` as
a subprocess; the old-project preset writes a standard-1 manifest (no uuid/id) and the legacy
section directly, unregistered, for `doctor --fix` to migrate. Tests that need a removed index entry edit the index file directly. Playground and old
project are named presets built on it. Real `bd` is used for the playground issues
(`bd create … --json`); the builder skips the test if `bd` is missing.

**Providers in code, overrides only configure them.** External things (screen manager, harness,
later beads) sit behind small providers; unit tests inject fakes in-process. End-to-end tests run
cl9 as a subprocess, where injection cannot reach, so the few env overrides below only configure
those providers (e.g. `CL9_CLAUDE` = the Claude provider's executable). No per-tool overrides.

**Overrides in one module.** One module reads `CL9_HOME`, `CL9_SKILL_HOME` and `CL9_CLAUDE`;
nothing else reads them. `skills.py` takes its base from `CL9_SKILL_HOME`; every place that builds a
Claude command line (resume commands, later `start`) substitutes `CL9_CLAUDE` for `claude` at run time; manifests always store plain `claude`.

**`CL9_HOME` and the index.** The index (`index.toml`: `next_id` + `[[project]] id, uuid, path,
registered`) is read and written by one module; no locking (concurrent registrations would be a
usage error); paths are stored resolved (`Path.resolve()`), so symlinked spellings map to one
entry. Identity: `uuid` (uuid4, in manifest and index) decides who a project is; `id` is the index
slot, mirrored into the manifest; `path` is location; `name` is a label. `doctor` classifies a
manifest as unregistered / moved / copied by its uuid. Parent links: `parent` + `parent_uuid`,
uuid wins. Migrations: `src/cl9/migrations/m0002.py` works on raw TOML (ADR 0004); `STANDARD = 2`.
`init` creates only what is missing and never modifies existing files or tool state, except
the two supported mutations (append `.cl9/` to `.gitignore`, add the pointer section to
`AGENTS.md`/separate `CLAUDE.md`); it refuses
when a manifest exists, and registers; `doctor --fix` registers an unregistered manifest; listing, `doctor` and the `.cl9/AGENTS.md` generator read projects and
children from the index only. `CL9_ROOT` and folder scans are removed; no backward compatibility;
existing projects are registered (and upgraded) by `cl9 doctor --fix`, never by `init`.

**Providers can be `none`.** `init --tasks-provider beads|none` and `--screen-manager
herdr|tmux|none` write the manifest fields that already exist; steps and doctor checks for a
provider are skipped when it is `none` (`TASK_PROVIDERS` gains `none`). The harness uses this, not
PATH tricks, for projects that need no beads.

**Layout.** `tests/unit/` (existing tests moved), `tests/e2e/` (conftest with fixtures,
`bin/fake-claude`, `tmux.py` helper, `test_lifecycle.py`). Marker `e2e` registered in `pyproject.toml`;
`make test` runs all, `make e2e` runs `-m e2e`.

## Risks / Trade-offs

- [Flaky timing with tmux and background processes] → poll on observable files with a timeout,
  fail with the captured pane on timeout, no fixed sleeps.
- [`bd` behaviour changes upstream (auto-commit, layout)] → the playground test pins what we rely
  on; a failure there is the early warning we want.
- [Fake drifts from real Claude] → the fake implements only the documented hook contract
  (ADR 0006); when Claude's behaviour surprises us, add it to the fake first, then fix cl9.
- [`bd` writes a Dolt database per project, slower than the rest] → only the playground uses `bd`;
  other projects are created with `--tasks-provider none`.

## Migration Plan

Move existing tests to `tests/unit/` and switch them to the cl9 overrides. No compatibility code.
Real projects on the owner's machine are out of scope for this change.
