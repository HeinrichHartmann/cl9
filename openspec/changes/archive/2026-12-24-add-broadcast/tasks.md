## 1. Labels, info, doctor --json
- [x] 1.1 `Manifest.labels` from `[labels]`; `selector_labels()` = labels with `type` fallback; doctor error on non-string values; unit tests
- [x] 1.2 `cl9 info [--json]`; fails outside a project
- [x] 1.3 `cl9 doctor --json` (result + findings, same exit code)

## 2. run and the environment rule
- [x] 2.1 `env.project_argv(root, argv)`: `direnv exec <root>` prefix when `.envrc` exists and direnv is on PATH; unit tests on the argv
- [x] 2.2 `cl9 run -- <cmd>`; exit code passes through; unit tests (exit code, cwd)
- [x] 2.3 `cl9/__main__.py`; `env.cl9_bin()` returns `CL9_BIN` or `[sys.executable, "-m", "cl9"]`; update callers and the global-state wording in docs

## 3. broadcast
- [x] 3.1 parse ids / `-l key=value` (missing label never matches), resolve against index; skip missing manifest and old standard; unknown ids fail before running; refuse nested `broadcast`
- [x] 3.2 read-only/changing table; confirmation only for changing (`--yes`; no tty → fail)
- [x] 3.3 sequential execution, stdin `/dev/null`, prefixed streaming, stop-on-failure for changing / keep going for read-only / `--keep-going`, summary, exit code
- [x] 3.4 `--json`: fail up front for commands without JSON; aggregate array
- [x] 3.5 unit test that `broadcast --yes run -- sh -c "echo hi"` passes `--` and args through unchanged
- [x] 3.6 one unit test walking the click command tree: every name in the read-only and JSON tables is a registered command, JSON-table commands have a `--json` option and others don't, every command has help text

## 4. global ls, remove ls
- [x] 4.1 `cl9 global` group with `ls`; remove `cl9 ls`; update skill text, README, design.md §10

## 5. e2e (fixtures without `.envrc`)
- [x] 5.1 playground: labels on some projects; `broadcast -l status=active --json info` selects exactly them; unlabelled ones excluded
- [x] 5.2 `broadcast --yes run -- false` stops at first; `--keep-going` runs all; unknown id and nested broadcast fail before running
- [x] 5.3 `broadcast doctor` replaces `ls --check` in the lifecycle test and keeps going; old-standard project skipped; `global ls` shows a missing manifest
- [x] 5.4 `make test` and `make e2e` green; `openspec validate add-broadcast --strict`
