## Context
ADR 0005 §4/§6/§7. Today `cl9 ls` reads the index and manifests directly. Index/registry code
is in `index.py` and `projects.py`; overrides in `env.py` (`CL9_BIN` is the cl9 executable used by
tests).

## Goals / Non-Goals
Goals: one cross-project code path; `info` and `run` as the first broadcastable commands; labels
and the minimal selector. Non-goals: start/send/msg, status hook, guards, parallelism.

## Decisions
- **Subprocess, not in-process.** `broadcast` re-invokes cl9 per project so each command sees
  exactly what it sees when run by hand (cwd, `.envrc`). Cost is ~100 ms per project, fine for
  ~20 projects. Executable: `env.cl9_bin()` → `CL9_BIN` or `[sys.executable, "-m", "cl9"]`
  (`sys.argv[0]` can be relative and breaks under another cwd); needs `cl9/__main__.py`.
- **Option parsing.** `broadcast` is a click command with `ignore_unknown_options` and
  `allow_interspersed_args=False`: its own options come before `<cmd>`, the rest is passed
  verbatim. The id list is the first positional when it matches `^\d+(,\d+)*$`.
- **`type` as label.** Selection reads `labels | {"type": m.type}` (manifest labels win). No
  migration now; moving `type` into `[labels]` waits until something needs it.
- **Output.** Lines streamed and prefixed `"<id> <name>| "`; stderr merged. With `--json`,
  output is captured per project and only the array goes to stdout.
- **Read-only vs changing**: one table (`info`; `doctor` without `--fix`). Read-only: no prompt,
  keep going (so `broadcast doctor` reports every unhealthy project). Changing: confirm, stop first.
- **Children get stdin `/dev/null`**: a prompting command fails or plans only, never hangs.
- **Skips**: missing manifest; standard older than cl9's ("needs `cl9 doctor --fix`").
- **Labels**: equality only; missing label never matches. "Active" is not defaulted here; `start`
  will define what an unlabelled project means for it.
- **direnv rule (shared with add-screen-config)**: `.envrc` exists and `direnv` on PATH → wrap;
  otherwise run plainly. e2e fixtures used by broadcast tests have no `.envrc` (the builder never
  runs `direnv allow`); the rule is unit-tested on the built argv.
- **`ls` removed, not aliased** (no compat layers). `ls --check` → `cl9 broadcast doctor`.
- **direnv**: only when `.envrc` exists and `direnv` is on PATH; otherwise run plainly. Shared
  helper used by `run` and `broadcast`.

## Risks / Trade-offs
- Running a command in every project is outward action → confirmation every time, `--yes` explicit.
- `direnv exec` on an unallowed `.envrc` fails; reported as that project's failure, not hidden.

## Open Questions
- none blocking.
