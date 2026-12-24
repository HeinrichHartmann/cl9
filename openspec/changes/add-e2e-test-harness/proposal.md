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

- **New: cl9-specific overrides, never `HOME`.** Redirecting `HOME` breaks uv (cache), git
  (identity) and other tools, so cl9 offers its own switches and tests use only those:
  - `CL9_HOME`: cl9's own global state (default `~/.cl9`);
  - `CL9_SKILL_HOME`: the base under which skills are installed (`.agents/skills`,
    `.claude/skills`; default `HOME`);
  - `CL9_CLAUDE`: the executable cl9 puts in place of `claude` in Claude command lines (default
    `claude`);
  - `CL9_BIN`: the cl9 executable cl9 and its helpers call back into (default `cl9`); tests always
    set it to the dev build under test, never the installed one.
- **New:** the project index `$CL9_HOME/index.toml` (ADR 0005) and project identity as four
  concerns: `uuid` (identity, never changes), `id` (index slot, low integer, never reused, used for
  selection), `path` (location, stored resolved), `name` (label, may clash). Parent links record
  `parent` (name) and `parent_uuid`. cl9 assumes the index exists: "all projects" and children come
  from the index only.
- **New:** the first v2 migration (standard 1 → 2: uuid, id, registration, `parent_uuid`), run by
  `cl9 doctor --fix`. Upgrades within v2 are supported; cl9 v1 projects are not.
- **Changed: `cl9 init` is non-intrusive.** Tools keep their own behaviour (`bd init` commits; cl9
  follows that). It creates what is missing from templates (`.cl9/`,
  manifest, wiki skeleton, beads, brief, `CLAUDE.md` link, `.gitignore`) and registers the project;
  it never changes a file or tool state that already exists, except two supported mutations
  (append `.cl9/` to an existing `.gitignore`; add the cl9 pointer section to an existing
  `AGENTS.md`, and to `CLAUDE.md` when that is a separate file), and refuses on an initialised project
  (manifest present). Bringing existing content in line is `cl9 doctor --fix`'s job, including
  registering, moving and upgrading.
- **BREAKING (pre-release), no backward compatibility:** remove `CL9_ROOT` and every folder scan.
  Existing standard-1 projects are upgraded and registered by `cl9 doctor --fix`.
- **New: providers are a per-project setting, `none` included.** `cl9 init --tasks-provider
  beads|none` and `--screen-manager herdr|tmux|none` (defaults `beads`, `herdr`) record the choice in
  the manifest (`[tasks] provider`, `[screen] manager`). `none` means cl9 neither creates nor checks
  that piece: no `bd init`, no tracker findings; no screen-manager behaviour.
- **New:** a pytest end-to-end harness under `tests/e2e/`:
  - sandbox fixture: temp folders for `CL9_HOME` and `CL9_SKILL_HOME`, `CL9_CLAUDE` = the fake,
    `CL9_BIN` = the dev build, inherited `TMUX*`/`CLAUDE_*`/`HERDR_*` variables cleared, `DO_NOT_TRACK=1` so bd writes no usage events under `~/.beads`; `HOME`,
    `PATH` and git config are left alone, and tests write nothing under `HOME`;
  - portfolio builder: declaratively creates projects (git repo, optional bare upstream, optional
    `.envrc`, parent links), including one realistic "playground" project (wiki pages with valid
    and invalid headers, loose files, real beads issues) and one "old" project (a standard-1
    manifest without uuid/id, the legacy fenced section from the pilot) for the upgrade test;
  - fake Claude: a fast POSIX shell script, selected via `CL9_CLAUDE`, that mimics the behaviour cl9 relies
    on (session ids, `--resume`, hook events, reacting to messages, simulated trust prompt /
    permission block / slow turn);
  - private headless tmux server as the screen manager under test (`tmux -L cl9-test-<random>`),
    killed after each test; "reboot" = `kill-server`.
- **New:** the first lifecycle test, written against today's commands (`init`, `doctor`,
  `doctor --fix`) and extended by each federation change (index, broadcast, start, send/msg,
  status) as its features land.
- Real `bd` is used in e2e tests; tests that need `bd` or `tmux` are skipped when missing. E2e
  tests are marked (`-m e2e`) and the whole suite finishes in under 30 seconds.

## Capabilities

### New Capabilities
- `global-state`: where cl9 keeps its own global state, the cl9-specific overrides (`CL9_HOME`,
  `CL9_SKILL_HOME`, `CL9_CLAUDE`, `CL9_BIN`), and that cl9 assumes no projects root.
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
- Tests: new `tests/e2e/` (fixtures, `fake-claude` script, tmux helper, lifecycle test); existing
  unit tests switch from `CL9_ROOT` to `CL9_HOME` and the index.
- Dev dependencies: none new in Python; `tmux` and `bd` as optional system tools for e2e.
- Docs: `docs/design.md` (§10), ADR 0005 (no projects root, index only, no backward compatibility). Real Claude, the Herdr adapter
  and performance are out of scope.
