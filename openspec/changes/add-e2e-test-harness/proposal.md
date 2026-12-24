# Proposal

## Why

cl9 is about to grow stateful, cross-project behaviour (project index, `broadcast`, master sessions
in a screen manager, status hooks, messages; ADR 0005, 0006). Today's 18 unit tests mock `bd`, never
start a process and never exercise more than one project, and the real-world surprises so far
(`bd init` auto-committing, a project nested inside another repo, symlinked projects) were found only
by piloting on the owner's live portfolio. We need an end-to-end harness first, so each federation
feature lands with a test of the real lifecycle, without touching the owner's machine state and
without spawning real Claude sessions.

## What Changes

- **New:** `CL9_HOME` environment variable relocates cl9's own global state (default `~/.cl9`), so
  a test (or a second setup) runs against an isolated index. Skill installs under `HOME`
  (`~/.agents/skills`, `~/.claude/skills`) are the one exception.
- **New:** the project index `$CL9_HOME/index.toml` (ADR 0005), minimal: `cl9 init` registers the
  project with the next low-integer id; ids are never reused. cl9 assumes the index exists: "all
  projects" and a project's children come from the index only.
- **BREAKING (pre-release), no backward compatibility:** remove `CL9_ROOT` and every folder scan.
  Existing projects are registered by hand once (re-running `cl9 init`).
- **New:** a pytest end-to-end harness under `tests/e2e/`:
  - sandbox fixture: temp folder as `HOME` and `CL9_HOME`, sandbox git identity, minimal `PATH`,
    inherited `TMUX*`/`CLAUDE_*`/`HERDR_*` variables cleared;
  - portfolio builder: declaratively creates projects (git repo, optional bare upstream, optional
    `.envrc`, parent links), including one realistic "playground" project (wiki pages with valid
    and invalid headers, loose files, real beads issues) and one "old" project (v1 leftovers,
    legacy fenced section) for upgrade tests;
  - fake Claude: a fast POSIX shell script on `PATH` as `claude` that mimics the behaviour cl9 relies
    on (session ids, `--resume`, hook events, reacting to messages, simulated trust prompt /
    permission block / slow turn);
  - private headless tmux server as the screen manager under test (`tmux -L cl9-test-<random>`),
    killed after each test; "reboot" = `kill-server`.
- **New:** the first lifecycle test, written against today's commands (`init`, `doctor`,
  `doctor --fix`) and extended by each federation change (index, broadcast, start, send/msg,
  status) as its features land.
- Real `bd` is used in e2e tests; tests that need `bd` or `tmux` are skipped when missing. E2e
  tests are marked (`-m e2e`) and the whole suite stays within a few seconds.

## Capabilities

### New Capabilities
- `global-state`: where cl9 keeps its own global state (`CL9_HOME`, default `~/.cl9`), and that cl9
  assumes no projects root.
- `project-index`: the index of known projects (low-integer ids, registration by `init`), the only
  source for "all projects" and for a project's children.
- `e2e-harness`: the end-to-end test harness contract: isolation, portfolio builder, fake Claude,
  private tmux screen manager, markers and skip rules.

### Modified Capabilities
(none; no specs exist yet; this is the project's first OpenSpec change)

## Impact

- Code: `src/cl9/manifest.py` (`portfolio_root`/`projects`/`children_of` replaced by index
  lookups), `src/cl9/init.py` (registers), `src/cl9/cli.py` (`ls` reads the index), the generated
  `.cl9/AGENTS.md` (children from the index), new modules for `CL9_HOME` and the index.
- Owner's portfolio: the 18 existing projects need one `cl9 init` each to be registered.
- Tests: new `tests/e2e/` (fixtures, `fake-claude` script, tmux helper, lifecycle test); existing
  unit tests switch from `CL9_ROOT` to `CL9_HOME` and the index.
- Dev dependencies: none new in Python; `tmux` and `bd` as optional system tools for e2e.
- Docs: `docs/design.md` (§10), ADR 0005 (no projects root, index only, no backward compatibility). Real Claude, the Herdr adapter
  and performance are out of scope.
